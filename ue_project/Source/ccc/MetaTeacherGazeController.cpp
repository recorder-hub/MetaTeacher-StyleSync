#include "MetaTeacherGazeController.h"

#include "Animation/AnimInstance.h"
#include "AnimNode_ControlRig.h"
#include "AnimNodes/AnimNode_ModifyCurve.h"
#include "Camera/PlayerCameraManager.h"
#include "Components/SkeletalMeshComponent.h"
#include "ControlRig.h"
#include "Engine/Engine.h"
#include "Engine/World.h"
#include "EngineUtils.h"
#include "GameFramework/PlayerController.h"
#include "HAL/FileManager.h"
#include "Kismet/GameplayStatics.h"
#include "Misc/FileHelper.h"
#include "Misc/Paths.h"
#include "Rigs/RigHierarchy.h"
#include "Dom/JsonObject.h"
#include "Serialization/JsonReader.h"
#include "Serialization/JsonSerializer.h"
#include "UObject/UnrealType.h"

namespace
{
FString NormalizeMetaTeacherAnimVariableName(const FString& Name)
{
	FString Result;
	for (const TCHAR Char : Name)
	{
		if (FChar::IsAlnum(Char))
		{
			Result.AppendChar(FChar::ToLower(Char));
		}
	}
	return Result;
}

FNumericProperty* FindMetaTeacherFloatingPointAnimProperty(UAnimInstance* AnimInstance, const FName& VariableName)
{
	if (!IsValid(AnimInstance) || VariableName.IsNone())
	{
		return nullptr;
	}

	if (FNumericProperty* DirectProperty = FindFProperty<FNumericProperty>(AnimInstance->GetClass(), VariableName))
	{
		if (DirectProperty->IsFloatingPoint())
		{
			return DirectProperty;
		}
	}

	const FString TargetName = NormalizeMetaTeacherAnimVariableName(VariableName.ToString());
	for (TFieldIterator<FProperty> It(AnimInstance->GetClass()); It; ++It)
	{
		FNumericProperty* NumericProperty = CastField<FNumericProperty>(*It);
		if (!NumericProperty || !NumericProperty->IsFloatingPoint())
		{
			continue;
		}

		const FString PropertyName = NormalizeMetaTeacherAnimVariableName(NumericProperty->GetName());
		const FString DisplayName = NormalizeMetaTeacherAnimVariableName(NumericProperty->GetDisplayNameText().ToString());
		if (PropertyName == TargetName || DisplayName == TargetName ||
			PropertyName.EndsWith(TargetName) || DisplayName.EndsWith(TargetName))
		{
			return NumericProperty;
		}
	}

	return nullptr;
}

bool HasMetaTeacherFloatingPointAnimProperty(USkeletalMeshComponent* MeshComponent, const FName& VariableName)
{
	if (!IsValid(MeshComponent))
	{
		return false;
	}

	return FindMetaTeacherFloatingPointAnimProperty(MeshComponent->GetAnimInstance(), VariableName) != nullptr;
}
}

AMetaTeacherGazeController::AMetaTeacherGazeController()
{
	PrimaryActorTick.bCanEverTick = true;
	PrimaryActorTick.bStartWithTickEnabled = true;
	PrimaryActorTick.TickGroup = TG_PrePhysics;
}

void AMetaTeacherGazeController::BeginPlay()
{
	Super::BeginPlay();

	// Current NewMap2 eye-contact test: force the bone-variable path even if
	// the placed controller actor still has old saved curve/morph settings.
	if (bForceEyeBoneMode || TargetActorNameContains.Contains(TEXT("BP_teacher_1")))
	{
		// BP_teacher_1 uses a MetaTeacher post-process AnimBP for pure eyeball
		// rotation. Do not drive eyeLook curves here; those are eyelid-coupled
		// on this character.
		bForceEyeBoneMode = true;
		bDriveEyeBoneVariables = true;
		bDriveAnimInstanceVariables = false;
		bDriveModifyCurveNode = false;
		bDriveEyeMorphTargets = false;
		bDebugForceEyePulse = false;
		bDriveVerticalEyeCurves = false;
		bCalibrateCurrentViewAsNeutral = true;
		MicroSaccadeAmount = FMath::Min(MicroSaccadeAmount, 0.0035f);
		EyeConvergence = FMath::Clamp(EyeConvergence, 0.004f, 0.012f);
		MaxEyeYawAmount = FMath::Min(MaxEyeYawAmount, 0.045f);
		MaxEyePitchAmount = FMath::Min(MaxEyePitchAmount, 0.030f);
	}

	AActor* TargetActor = FindTargetActor();
	if (bDisableDuplicateControllersForSameTarget && IsValid(TargetActor))
	{
		for (TActorIterator<AMetaTeacherGazeController> It(GetWorld()); It; ++It)
		{
			AMetaTeacherGazeController* OtherController = *It;
			if (!IsValid(OtherController) || OtherController == this)
			{
				continue;
			}

			if (OtherController->GetUniqueID() < GetUniqueID() && OtherController->FindTargetActor() == TargetActor)
			{
				bDisabledAsDuplicate = true;
				bShowDebugMessages = false;
				SetActorTickEnabled(false);
				return;
			}
		}
	}

	CachedTargetActor = TargetActor;
	CachedFaceComponent = FindFaceComponent(TargetActor);
	CachedBodyComponent = FindNamedSkeletalMeshComponent(TargetActor, BodyComponentName);
	if (IsValid(TargetActor))
	{
		InitialActorRotation = TargetActor->GetActorRotation();
	}
	if (USkeletalMeshComponent* FaceComponent = CachedFaceComponent.Get())
	{
		InitialFaceRelativeRotation = FaceComponent->GetRelativeRotation();
		ConfigureFaceComponentForRuntimeDrive();
	}
	if (USkeletalMeshComponent* BodyComponent = CachedBodyComponent.Get())
	{
		BodyComponent->AddTickPrerequisiteActor(this);
	}
	LoadHeadMotionPlan();
	GetHeadMotionPlanFileTimestamp(LastHeadMotionPlanTimestamp);
}

void AMetaTeacherGazeController::Tick(float DeltaSeconds)
{
	Super::Tick(DeltaSeconds);
	if (bDisabledAsDuplicate)
	{
		return;
	}

	HeadMotionPlaybackTime += DeltaSeconds;
	PollHeadMotionPlanFileChange(DeltaSeconds);
	UpdateGaze(DeltaSeconds);
}

bool AMetaTeacherGazeController::HasGazeTarget() const
{
	return CachedTargetActor.IsValid() && CachedFaceComponent.IsValid();
}

float AMetaTeacherGazeController::GetCurrentEyeLookDown() const
{
	return CurrentEyeLookDown;
}

FRotator AMetaTeacherGazeController::GetCurrentHeadOffset() const
{
	return CurrentHeadOffset;
}

bool AMetaTeacherGazeController::ReloadHeadMotionPlanAndRestart()
{
	HeadMotionPlaybackTime = 0.0f;
	LoadHeadMotionPlan();
	GetHeadMotionPlanFileTimestamp(LastHeadMotionPlanTimestamp);
	return bHeadMotionPlanLoaded;
}

AActor* AMetaTeacherGazeController::FindTargetActor() const
{
	UWorld* World = GetWorld();
	if (!World)
	{
		return nullptr;
	}

	for (TActorIterator<AActor> It(World); It; ++It)
	{
		AActor* Actor = *It;
		if (!IsValid(Actor))
		{
			continue;
		}

		const FString Label = Actor->GetActorLabel();
		const FString Name = Actor->GetName();
		const FString ClassName = Actor->GetClass() ? Actor->GetClass()->GetName() : FString();
		if (Label.Contains(TargetActorNameContains) || Name.Contains(TargetActorNameContains) || ClassName.Contains(TargetActorNameContains))
		{
			return Actor;
		}
	}

	return nullptr;
}

USkeletalMeshComponent* AMetaTeacherGazeController::FindFaceComponent(AActor* TargetActor) const
{
	if (!IsValid(TargetActor))
	{
		return nullptr;
	}

	TArray<USkeletalMeshComponent*> MeshComponents;
	TargetActor->GetComponents<USkeletalMeshComponent>(MeshComponents);
	USkeletalMeshComponent* FaceLikeComponent = nullptr;
	USkeletalMeshComponent* FirstValidComponent = nullptr;

	for (USkeletalMeshComponent* MeshComponent : MeshComponents)
	{
		if (!IsValid(MeshComponent))
		{
			continue;
		}

		if (!FirstValidComponent)
		{
			FirstValidComponent = MeshComponent;
		}

		const FString ComponentName = MeshComponent->GetName();
		if (ComponentName.Equals(FaceComponentName, ESearchCase::IgnoreCase) || ComponentName.Contains(FaceComponentName, ESearchCase::IgnoreCase))
		{
			return MeshComponent;
		}

		if (HasMetaTeacherFloatingPointAnimProperty(MeshComponent, TEXT("EyeYawDeg")) ||
			HasMetaTeacherFloatingPointAnimProperty(MeshComponent, TEXT("EyePitchDeg")) ||
			HasMetaTeacherFloatingPointAnimProperty(MeshComponent, TEXT("BlinkAlpha")))
		{
			return MeshComponent;
		}

		if (UAnimInstance* AnimInstance = MeshComponent->GetAnimInstance())
		{
			const FString AnimClassName = AnimInstance->GetClass() ? AnimInstance->GetClass()->GetName() : FString();
			if (!FaceLikeComponent && AnimClassName.Contains(TEXT("face"), ESearchCase::IgnoreCase))
			{
				FaceLikeComponent = MeshComponent;
			}
		}
	}

	return FaceLikeComponent ? FaceLikeComponent : FirstValidComponent;
}

USkeletalMeshComponent* AMetaTeacherGazeController::FindNamedSkeletalMeshComponent(AActor* TargetActor, const FString& ComponentNameHint) const
{
	if (!IsValid(TargetActor))
	{
		return nullptr;
	}

	TArray<USkeletalMeshComponent*> MeshComponents;
	TargetActor->GetComponents<USkeletalMeshComponent>(MeshComponents);
	for (USkeletalMeshComponent* MeshComponent : MeshComponents)
	{
		if (!IsValid(MeshComponent))
		{
			continue;
		}

		const FString ComponentName = MeshComponent->GetName();
		if (ComponentName.Equals(ComponentNameHint, ESearchCase::IgnoreCase) || ComponentName.Contains(ComponentNameHint, ESearchCase::IgnoreCase))
		{
			return MeshComponent;
		}
	}

	return MeshComponents.Num() > 0 ? MeshComponents[0] : nullptr;
}

bool AMetaTeacherGazeController::GetViewerLocation(FVector& OutLocation) const
{
	UWorld* World = GetWorld();
	if (!World)
	{
		return false;
	}

	if (bUsePlayerCameraFirst)
	{
		if (APlayerController* PC = UGameplayStatics::GetPlayerController(World, 0))
		{
			if (APlayerCameraManager* CameraManager = PC->PlayerCameraManager)
			{
				OutLocation = CameraManager->GetCameraLocation();
				return true;
			}
		}
	}

	for (TActorIterator<AActor> It(World); It; ++It)
	{
		AActor* Actor = *It;
		if (!IsValid(Actor))
		{
			continue;
		}

		const FString Label = Actor->GetActorLabel();
		const FString Name = Actor->GetName();
		if (Label.Contains(CameraActorNameContains) || Name.Contains(CameraActorNameContains))
		{
			OutLocation = Actor->GetActorLocation();
			return true;
		}
	}

	return false;
}

void AMetaTeacherGazeController::UpdateGaze(float DeltaSeconds)
{
	PlaybackTime += DeltaSeconds;

	if (!CachedTargetActor.IsValid())
	{
		CachedTargetActor = FindTargetActor();
		if (AActor* NewTargetActor = CachedTargetActor.Get())
		{
			InitialActorRotation = NewTargetActor->GetActorRotation();
		}
	}
	if (!CachedFaceComponent.IsValid())
	{
		CachedFaceComponent = FindFaceComponent(CachedTargetActor.Get());
		if (USkeletalMeshComponent* FaceComponent = CachedFaceComponent.Get())
		{
			InitialFaceRelativeRotation = FaceComponent->GetRelativeRotation();
			ConfigureFaceComponentForRuntimeDrive();
		}
	}
	if (!CachedBodyComponent.IsValid())
	{
		CachedBodyComponent = FindNamedSkeletalMeshComponent(CachedTargetActor.Get(), BodyComponentName);
		if (USkeletalMeshComponent* BodyComponent = CachedBodyComponent.Get())
		{
			BodyComponent->AddTickPrerequisiteActor(this);
		}
	}

	AActor* TargetActor = CachedTargetActor.Get();
	USkeletalMeshComponent* FaceComponent = CachedFaceComponent.Get();
	if (!IsValid(TargetActor) || !IsValid(FaceComponent))
	{
		ShowDebugMessage(TEXT("MetaTeacherGaze: target/Face not found"), FColor::Red);
		return;
	}
	if (!bRuntimeProbeWritten)
	{
		WriteRuntimeProbe();
	}

	FVector ViewerLocation;
	if (!GetViewerLocation(ViewerLocation))
	{
		ShowDebugMessage(TEXT("MetaTeacherGaze: viewer camera not found"), FColor::Red);
		return;
	}

	FVector EyeOrigin = FVector::ZeroVector;
	if (!GetEyeOrigin(EyeOrigin))
	{
		ShowDebugMessage(TEXT("MetaTeacherGaze: eye origin not found"), FColor::Red);
		return;
	}
	const FVector ToViewerWorld = (ViewerLocation - EyeOrigin).GetSafeNormal();
	if (ToViewerWorld.IsNearlyZero())
	{
		return;
	}

	const FVector ToViewerLocal = FaceComponent->GetComponentTransform().InverseTransformVectorNoScale(ToViewerWorld).GetSafeNormal();
	const float LocalYawDeg = FMath::RadiansToDegrees(FMath::Atan2(ToViewerLocal.Y, ToViewerLocal.X));
	const float LocalPitchDeg = FMath::RadiansToDegrees(FMath::Atan2(ToViewerLocal.Z, FMath::Sqrt(ToViewerLocal.X * ToViewerLocal.X + ToViewerLocal.Y * ToViewerLocal.Y)));
	if (bCalibrateCurrentViewAsNeutral && !bHasNeutralGaze)
	{
		NeutralLocalYawDeg = LocalYawDeg;
		NeutralLocalPitchDeg = LocalPitchDeg;
		bHasNeutralGaze = true;
		ShowDebugMessage(
			FString::Printf(TEXT("MetaTeacherGaze: neutral yaw %.2f pitch %.2f"), NeutralLocalYawDeg, NeutralLocalPitchDeg),
			FColor::Cyan);
	}

	const float GazeYawDeg = ApplyNeutralDeadZone(bCalibrateCurrentViewAsNeutral ? LocalYawDeg - NeutralLocalYawDeg : LocalYawDeg);
	const float GazePitchDeg = ApplyNeutralDeadZone(bCalibrateCurrentViewAsNeutral ? LocalPitchDeg - NeutralLocalPitchDeg : LocalPitchDeg);

	const float TargetHeadYaw = FMath::Clamp(GazeYawDeg * 0.45f, -MaxHeadYawDeg, MaxHeadYawDeg) * GazeStrength;
	const float TargetHeadPitch = FMath::Clamp(GazePitchDeg * 0.45f + HeadPitchBiasDeg, -MaxHeadPitchDeg, MaxHeadPitchDeg) * GazeStrength;
	float TargetHeadRoll = 0.0f;
	float ProceduralHeadYaw = 0.0f;
	float ProceduralHeadPitch = 0.0f;
	if (bAddProceduralHeadMotion)
	{
		const float HeadT = PlaybackTime * FMath::Max(0.0f, HeadIdleSpeed);
		ProceduralHeadYaw = FMath::Sin(HeadT * 1.13f) * HeadIdleYawDeg;
		ProceduralHeadPitch = FMath::Sin(HeadT * 0.83f + 1.7f) * HeadIdlePitchDeg;
		TargetHeadRoll = FMath::Sin(HeadT * 0.67f + 2.4f) * HeadIdleRollDeg;
	}
	const FRotator TargetHeadOffset(TargetHeadPitch + ProceduralHeadPitch, TargetHeadYaw + ProceduralHeadYaw, TargetHeadRoll);
	CurrentHeadOffset = FMath::RInterpTo(CurrentHeadOffset, TargetHeadOffset, DeltaSeconds, InterpSpeed);

	if (bDriveActorYawTowardViewer)
	{
		const float TargetActorYawOffset = FMath::Clamp(GazeYawDeg * 0.18f, -MaxActorYawDeg, MaxActorYawDeg) * GazeStrength;
		CurrentActorYawOffset = FMath::FInterpTo(CurrentActorYawOffset, TargetActorYawOffset, DeltaSeconds, InterpSpeed * 0.45f);
		TargetActor->SetActorRotation(InitialActorRotation + FRotator(0.0f, CurrentActorYawOffset, 0.0f));
	}

	const float EyeYaw = FMath::Clamp(GazeYawDeg / 35.0f, -MaxEyeYawAmount, MaxEyeYawAmount) * GazeStrength;
	const float EyePitch = FMath::Clamp(GazePitchDeg / 30.0f, -MaxEyePitchAmount, MaxEyePitchAmount) * GazeStrength;
	const float TargetEyeYawDeg = FMath::Clamp(GazeYawDeg, -MaxEyeBoneYawDeg, MaxEyeBoneYawDeg) * GazeStrength;
	const float TargetEyePitchDeg = FMath::Clamp(GazePitchDeg + EyeBonePitchBiasDeg, -MaxEyeBonePitchDeg, MaxEyeBonePitchDeg) * GazeStrength;

	const float TargetEyeDown = bDriveVerticalEyeCurves ? FMath::Clamp(EyeLookDownBias * GazeStrength - EyePitch, 0.0f, 1.0f) : 0.0f;
	const float TargetEyeUp = bDriveVerticalEyeCurves ? FMath::Clamp((EyeLookUpBias + EyePitch) * GazeStrength, 0.0f, 1.0f) : 0.0f;
	const float TargetEyeLeft = FMath::Clamp(-EyeYaw, 0.0f, 1.0f);
	const float TargetEyeRight = FMath::Clamp(EyeYaw, 0.0f, 1.0f);

	CurrentEyeLookDown = FMath::FInterpTo(CurrentEyeLookDown, TargetEyeDown, DeltaSeconds, InterpSpeed);
	CurrentEyeLookUp = FMath::FInterpTo(CurrentEyeLookUp, TargetEyeUp, DeltaSeconds, InterpSpeed);
	CurrentEyeLookLeft = FMath::FInterpTo(CurrentEyeLookLeft, TargetEyeLeft, DeltaSeconds, InterpSpeed);
	CurrentEyeLookRight = FMath::FInterpTo(CurrentEyeLookRight, TargetEyeRight, DeltaSeconds, InterpSpeed);
	CurrentEyeYawDeg = FMath::FInterpTo(CurrentEyeYawDeg, TargetEyeYawDeg, DeltaSeconds, InterpSpeed);
	CurrentEyePitchDeg = FMath::FInterpTo(CurrentEyePitchDeg, TargetEyePitchDeg, DeltaSeconds, InterpSpeed);
	UpdateMicroSaccade(DeltaSeconds);

	if (bForceEyeBoneMode || TargetActorNameContains.Contains(TEXT("BP_teacher_1")))
	{
		// Keep old per-level instance settings from disabling the active gaze path.
		// Drive only the post-process eye-bone variables.
		bForceEyeBoneMode = true;
		bDriveEyeBoneVariables = true;
		bDriveAnimInstanceVariables = false;
		bDriveModifyCurveNode = false;
		bDriveEyeMorphTargets = false;
		bDebugForceEyePulse = false;
		bDriveVerticalEyeCurves = false;
		bCalibrateCurrentViewAsNeutral = true;
		MicroSaccadeAmount = FMath::Min(MicroSaccadeAmount, 0.0035f);
		EyeConvergence = FMath::Clamp(EyeConvergence, 0.004f, 0.012f);
		MaxEyeYawAmount = FMath::Min(MaxEyeYawAmount, 0.045f);
		MaxEyePitchAmount = FMath::Min(MaxEyePitchAmount, 0.030f);
	}

	if (bDriveFaceComponentRotation)
	{
		FaceComponent->SetRelativeRotation(InitialFaceRelativeRotation + CurrentHeadOffset);
	}

	if (bDriveAnimInstanceVariables || bDriveModifyCurveNode)
	{
		ApplyEyeModifyCurves();
	}

	if (bDriveEyeBoneVariables)
	{
		UpdateEyeBoneVariables();
	}

	if (bDriveBodyAnimInstanceHeadVariables)
	{
		UpdateBodyHeadVariables();
	}

	if (bDriveBodyAnimInstanceBreathing)
	{
		UpdateBodyBreathingVariables();
	}

	if (bDriveEyeMorphTargets)
	{
		ApplyEyeMorphTargets();
	}

	ApplyNeutralEyeRelax();
}

void AMetaTeacherGazeController::ConfigureFaceComponentForRuntimeDrive()
{
	USkeletalMeshComponent* FaceComponent = CachedFaceComponent.Get();
	if (!IsValid(FaceComponent))
	{
		return;
	}

	FaceComponent->SetForcedLOD(1);
	FaceComponent->SetUpdateAnimationInEditor(true);

	if (!bFaceTickPrerequisiteAdded)
	{
		FaceComponent->AddTickPrerequisiteActor(this);
		bFaceTickPrerequisiteAdded = true;
	}
}

void AMetaTeacherGazeController::UpdateBodyHeadVariables()
{
	USkeletalMeshComponent* BodyComponent = CachedBodyComponent.Get();
	if (!IsValid(BodyComponent))
	{
		ShowDebugMessage(TEXT("MetaTeacherGaze: Body component not found"), FColor::Red);
		return;
	}

	const float T = PlaybackTime * FMath::Max(0.0f, BodyHeadMotionSpeed);
	const bool bSpeechPlanActive =
		HeadMotionPlanDurationSec > 0.0f &&
		HeadMotionPlaybackTime <= HeadMotionPlanDurationSec + 0.25f;
	const bool bSuppressHeadYaw =
		bSuppressHeadYawDuringSpeechPlan &&
		(bSpeechPlanActive || TargetActorNameContains.Contains(TEXT("BP_teacher_1")));
	const float IdleScale = bHeadMotionPlanLoaded ? IdleHeadMotionScaleWhenPlanLoaded : 1.0f;
	float HeadYawDeg = bSuppressHeadYaw ? 0.0f : FMath::Sin(T * 1.0f) * BodyHeadYawAmplitudeDeg * IdleScale;
	float HeadPitchDeg = BodyHeadPitchBiasDeg + FMath::Sin(T * 0.73f + 1.4f) * BodyHeadPitchAmplitudeDeg * IdleScale;
	float HeadRollDeg = FMath::Sin(T * 0.57f + 2.1f) * BodyHeadRollAmplitudeDeg * IdleScale;

	float PlanYawDeg = 0.0f;
	float PlanPitchDeg = 0.0f;
	float PlanRollDeg = 0.0f;
	EvaluateHeadMotionPlan(PlanYawDeg, PlanPitchDeg, PlanRollDeg);
	HeadYawDeg += PlanYawDeg;
	HeadPitchDeg += PlanPitchDeg;
	HeadRollDeg += PlanRollDeg;

	const float HeadYawSpineDeg = HeadYawDeg * 0.25f;
	const float HeadYawNeckDeg = HeadYawDeg * 0.50f;
	const float HeadYawHeadDeg = HeadYawDeg * 0.25f;
	const float HeadPitchNeckDeg = HeadPitchDeg * 0.60f;
	const float HeadPitchHeadDeg = HeadPitchDeg * 0.40f;
	const float HeadRollHeadDeg = HeadRollDeg;

	const bool bWroteAny =
		SetAnimInstanceFloatVariable(BodyComponent, TEXT("HeadYawDeg"), HeadYawDeg, false) |
		SetAnimInstanceFloatVariable(BodyComponent, TEXT("HeadPitchDeg"), HeadPitchDeg, false) |
		SetAnimInstanceFloatVariable(BodyComponent, TEXT("HeadRollDeg"), HeadRollDeg, false) |
		SetAnimInstanceFloatVariable(BodyComponent, TEXT("HeadYawSpineDeg"), HeadYawSpineDeg, false) |
		SetAnimInstanceFloatVariable(BodyComponent, TEXT("HeadYawNeckDeg"), HeadYawNeckDeg, false) |
		SetAnimInstanceFloatVariable(BodyComponent, TEXT("HeadYawHeadDeg"), HeadYawHeadDeg, false) |
		SetAnimInstanceFloatVariable(BodyComponent, TEXT("HeadPitchNeckDeg"), HeadPitchNeckDeg, false) |
		SetAnimInstanceFloatVariable(BodyComponent, TEXT("HeadPitchHeadDeg"), HeadPitchHeadDeg, false) |
		SetAnimInstanceFloatVariable(BodyComponent, TEXT("HeadRollHeadDeg"), HeadRollHeadDeg, false);

	if (bWroteAny)
	{
		ShowDebugMessage(FString::Printf(TEXT("MetaTeacherHead: yaw %.2f pitch %.2f roll %.2f"), HeadYawDeg, HeadPitchDeg, HeadRollDeg), FColor::Green);
	}
}

void AMetaTeacherGazeController::UpdateBodyBreathingVariables()
{
	USkeletalMeshComponent* BodyComponent = CachedBodyComponent.Get();
	if (!IsValid(BodyComponent))
	{
		return;
	}

	const float CycleSec = FMath::Max(1.0f, BreathCycleSec);
	const float NormalizedPhase = FMath::Fmod(PlaybackTime / CycleSec, 1.0f);
	const auto Smooth01 = [](float X)
	{
		const float ClampedX = FMath::Clamp(X, 0.0f, 1.0f);
		return ClampedX * ClampedX * (3.0f - 2.0f * ClampedX);
	};

	// Faster inhale, slower exhale, then a short rest. This reads closer to calm breathing than a pure sine.
	constexpr float InhaleFraction = 0.36f;
	constexpr float ExhaleFraction = 0.54f;
	float BreathAmount = 0.0f;
	if (NormalizedPhase < InhaleFraction)
	{
		BreathAmount = Smooth01(NormalizedPhase / InhaleFraction);
	}
	else if (NormalizedPhase < InhaleFraction + ExhaleFraction)
	{
		BreathAmount = 1.0f - Smooth01((NormalizedPhase - InhaleFraction) / ExhaleFraction);
	}
	BreathAmount = FMath::Clamp(BreathAmount + FMath::Sin(PlaybackTime * 0.37f) * 0.025f, 0.0f, 1.0f);

	const float ChestLiftCm = BreathAmount * BreathChestLiftCm;
	const float ChestPitchDeg = BreathAmount * BreathChestPitchDeg;
	SetAnimInstanceFloatVariable(BodyComponent, TEXT("BreathAmount"), BreathAmount, true);
	SetAnimInstanceFloatVariable(BodyComponent, TEXT("BreathChestLiftCm"), ChestLiftCm, false);
	SetAnimInstanceFloatVariable(BodyComponent, TEXT("BreathChestPitchDeg"), ChestPitchDeg, false);
}

void AMetaTeacherGazeController::LoadHeadMotionPlan()
{
	HeadMotionEvents.Reset();
	HeadMotionPlanDurationSec = 0.0f;
	bHeadMotionPlanLoaded = false;

	if (!bUseHeadMotionPlan || HeadMotionPlanPath.IsEmpty())
	{
		return;
	}

	FString JsonText;
	if (!FFileHelper::LoadFileToString(JsonText, *HeadMotionPlanPath))
	{
		ShowDebugMessage(FString::Printf(TEXT("MetaTeacherHead: no plan %s"), *HeadMotionPlanPath), FColor::Yellow);
		return;
	}

	TSharedPtr<FJsonObject> RootObject;
	const TSharedRef<TJsonReader<>> Reader = TJsonReaderFactory<>::Create(JsonText);
	if (!FJsonSerializer::Deserialize(Reader, RootObject) || !RootObject.IsValid())
	{
		ShowDebugMessage(TEXT("MetaTeacherHead: invalid head motion JSON"), FColor::Red);
		return;
	}

	double RootDurationSec = 0.0;
	RootObject->TryGetNumberField(TEXT("duration_sec"), RootDurationSec);
	HeadMotionPlanDurationSec = FMath::Max(0.0f, static_cast<float>(RootDurationSec));

	const TSharedPtr<FJsonObject>* GazeStylePlayback = nullptr;
	if (RootObject->TryGetObjectField(TEXT("gaze_style_playback"), GazeStylePlayback) && GazeStylePlayback && GazeStylePlayback->IsValid())
	{
		double NumberValue = 0.0;
		if ((*GazeStylePlayback)->TryGetNumberField(TEXT("eye_bone_micro_saccade_yaw_deg"), NumberValue))
		{
			EyeBoneMicroSaccadeYawDeg = FMath::Clamp(static_cast<float>(NumberValue), 0.0f, 5.0f);
		}
		if ((*GazeStylePlayback)->TryGetNumberField(TEXT("eye_bone_micro_saccade_pitch_deg"), NumberValue))
		{
			EyeBoneMicroSaccadePitchDeg = FMath::Clamp(static_cast<float>(NumberValue), 0.0f, 5.0f);
		}
		if ((*GazeStylePlayback)->TryGetNumberField(TEXT("micro_saccade_interval_min_sec"), NumberValue))
		{
			MicroSaccadeIntervalMin = FMath::Clamp(static_cast<float>(NumberValue), 0.1f, 10.0f);
		}
		if ((*GazeStylePlayback)->TryGetNumberField(TEXT("micro_saccade_interval_max_sec"), NumberValue))
		{
			MicroSaccadeIntervalMax = FMath::Clamp(static_cast<float>(NumberValue), MicroSaccadeIntervalMin, 12.0f);
		}
		ShowDebugMessage(
			FString::Printf(
				TEXT("MetaTeacherGaze: loaded gaze style yaw %.2f pitch %.2f"),
				EyeBoneMicroSaccadeYawDeg,
				EyeBoneMicroSaccadePitchDeg),
			FColor::Green);
	}

	const TArray<TSharedPtr<FJsonValue>>* EventsArray = nullptr;
	if ((!RootObject->TryGetArrayField(TEXT("head_events"), EventsArray) && !RootObject->TryGetArrayField(TEXT("events"), EventsArray)) || !EventsArray)
	{
		return;
	}

	for (const TSharedPtr<FJsonValue>& EventValue : *EventsArray)
	{
		const TSharedPtr<FJsonObject>* EventObjectPtr = nullptr;
		if (!EventValue.IsValid() || !EventValue->TryGetObject(EventObjectPtr) || !EventObjectPtr || !EventObjectPtr->IsValid())
		{
			continue;
		}

		const TSharedPtr<FJsonObject>& EventObject = *EventObjectPtr;
		FString MotionDomain;
		if (EventObject->TryGetStringField(TEXT("motion_domain"), MotionDomain) && !MotionDomain.Equals(TEXT("head"), ESearchCase::IgnoreCase))
		{
			continue;
		}

		FMetaTeacherHeadMotionEvent Event;
		EventObject->TryGetStringField(TEXT("event_type"), Event.EventType);
		double NumberValue = 0.0;
		if (EventObject->TryGetNumberField(TEXT("start_sec"), NumberValue))
		{
			Event.StartSec = FMath::Max(0.0f, static_cast<float>(NumberValue));
		}
		if (EventObject->TryGetNumberField(TEXT("duration_sec"), NumberValue))
		{
			Event.DurationSec = static_cast<float>(NumberValue);
		}
		if (EventObject->TryGetNumberField(TEXT("strength"), NumberValue))
		{
			Event.Strength = static_cast<float>(NumberValue);
		}
		if (EventObject->TryGetNumberField(TEXT("yaw_deg"), NumberValue))
		{
			Event.YawDeg = static_cast<float>(NumberValue);
		}
		if (EventObject->TryGetNumberField(TEXT("pitch_deg"), NumberValue))
		{
			Event.PitchDeg = static_cast<float>(NumberValue);
		}
		if (EventObject->TryGetNumberField(TEXT("roll_deg"), NumberValue))
		{
			Event.RollDeg = static_cast<float>(NumberValue);
		}
		if (EventObject->TryGetNumberField(TEXT("attack_sec"), NumberValue))
		{
			Event.AttackSec = static_cast<float>(NumberValue);
		}
		if (EventObject->TryGetNumberField(TEXT("release_sec"), NumberValue))
		{
			Event.ReleaseSec = static_cast<float>(NumberValue);
		}

		Event.DurationSec = FMath::Max(0.0f, Event.DurationSec);
		Event.AttackSec = FMath::Max(0.0f, Event.AttackSec);
		Event.ReleaseSec = FMath::Max(0.0f, Event.ReleaseSec);
		if (Event.DurationSec <= 0.0f)
		{
			continue;
		}

		HeadMotionEvents.Add(Event);
		HeadMotionPlanDurationSec = FMath::Max(HeadMotionPlanDurationSec, Event.StartSec + Event.DurationSec);
	}

	bHeadMotionPlanLoaded = HeadMotionEvents.Num() > 0;
}

void AMetaTeacherGazeController::PollHeadMotionPlanFileChange(float DeltaSeconds)
{
	if (!bAutoReloadHeadMotionPlanOnFileChange || !bUseHeadMotionPlan || HeadMotionPlanPath.IsEmpty())
	{
		return;
	}

	TimeUntilNextHeadMotionPlanPollSec -= DeltaSeconds;
	if (TimeUntilNextHeadMotionPlanPollSec > 0.0f)
	{
		return;
	}
	TimeUntilNextHeadMotionPlanPollSec = FMath::Max(0.05f, HeadMotionPlanFilePollIntervalSec);

	FDateTime CurrentTimestamp = FDateTime::MinValue();
	if (!GetHeadMotionPlanFileTimestamp(CurrentTimestamp))
	{
		return;
	}

	if (CurrentTimestamp == LastHeadMotionPlanTimestamp)
	{
		return;
	}

	HeadMotionPlaybackTime = 0.0f;
	LoadHeadMotionPlan();
	LastHeadMotionPlanTimestamp = CurrentTimestamp;
}

bool AMetaTeacherGazeController::GetHeadMotionPlanFileTimestamp(FDateTime& OutTimestamp) const
{
	OutTimestamp = FDateTime::MinValue();
	if (HeadMotionPlanPath.IsEmpty())
	{
		return false;
	}

	OutTimestamp = IFileManager::Get().GetTimeStamp(*HeadMotionPlanPath);
	return OutTimestamp.GetTicks() > 0;
}

void AMetaTeacherGazeController::EvaluateHeadMotionPlan(float& OutYawDeg, float& OutPitchDeg, float& OutRollDeg) const
{
	OutYawDeg = 0.0f;
	OutPitchDeg = 0.0f;
	OutRollDeg = 0.0f;

	if (!bUseHeadMotionPlan || !bHeadMotionPlanLoaded || HeadMotionEvents.Num() <= 0)
	{
		return;
	}

	float PlanTime = HeadMotionPlaybackTime;
	if (bLoopHeadMotionPlan && HeadMotionPlanDurationSec > 0.0f)
	{
		PlanTime = FMath::Fmod(HeadMotionPlaybackTime, HeadMotionPlanDurationSec);
	}

	for (const FMetaTeacherHeadMotionEvent& Event : HeadMotionEvents)
	{
		const float Alpha = EvaluateHeadMotionEventAlpha(Event, PlanTime) * HeadMotionPlanBlend;
		if (Alpha <= 0.0f)
		{
			continue;
		}

		OutYawDeg += Event.YawDeg * Event.Strength * Alpha;
		OutPitchDeg += Event.PitchDeg * Event.Strength * Alpha;
		OutRollDeg += Event.RollDeg * Event.Strength * Alpha;
	}

	OutYawDeg = FMath::Clamp(OutYawDeg, -8.0f, 8.0f);
	OutPitchDeg = FMath::Clamp(OutPitchDeg, -5.0f, 5.0f);
	OutRollDeg = FMath::Clamp(OutRollDeg, -3.0f, 3.0f);
}

float AMetaTeacherGazeController::EvaluateHeadMotionEventAlpha(const FMetaTeacherHeadMotionEvent& Event, float TimeSec) const
{
	const float EventEndSec = Event.StartSec + Event.DurationSec;
	if (TimeSec < Event.StartSec || TimeSec > EventEndSec || Event.DurationSec <= 0.0f)
	{
		return 0.0f;
	}

	float AttackSec = Event.AttackSec;
	float ReleaseSec = Event.ReleaseSec;
	if (AttackSec + ReleaseSec > Event.DurationSec && AttackSec + ReleaseSec > 0.0f)
	{
		const float Scale = Event.DurationSec / (AttackSec + ReleaseSec);
		AttackSec *= Scale;
		ReleaseSec *= Scale;
	}

	const float LocalTime = TimeSec - Event.StartSec;
	const auto Smooth01 = [](float X)
	{
		const float ClampedX = FMath::Clamp(X, 0.0f, 1.0f);
		return ClampedX * ClampedX * (3.0f - 2.0f * ClampedX);
	};

	if (AttackSec > 0.0f && LocalTime < AttackSec)
	{
		return Smooth01(LocalTime / AttackSec);
	}

	const float ReleaseStartSec = Event.DurationSec - ReleaseSec;
	if (ReleaseSec > 0.0f && LocalTime > ReleaseStartSec)
	{
		return 1.0f - Smooth01((LocalTime - ReleaseStartSec) / ReleaseSec);
	}

	return 1.0f;
}

void AMetaTeacherGazeController::UpdateMicroSaccade(float DeltaSeconds)
{
	if (MicroSaccadeAmount <= 0.0f)
	{
		CurrentSaccadeX = 0.0f;
		CurrentSaccadeY = 0.0f;
		TargetSaccadeX = 0.0f;
		TargetSaccadeY = 0.0f;
		return;
	}

	TimeToNextSaccade -= DeltaSeconds;
	if (TimeToNextSaccade <= 0.0f)
	{
		TargetSaccadeX = FMath::FRandRange(-MicroSaccadeAmount, MicroSaccadeAmount);
		TargetSaccadeY = FMath::FRandRange(-MicroSaccadeAmount * 0.6f, MicroSaccadeAmount * 0.6f);
		TimeToNextSaccade = FMath::FRandRange(
			FMath::Max(0.1f, MicroSaccadeIntervalMin),
			FMath::Max(MicroSaccadeIntervalMin, MicroSaccadeIntervalMax));
	}

	CurrentSaccadeX = FMath::FInterpTo(CurrentSaccadeX, TargetSaccadeX, DeltaSeconds, InterpSpeed * 1.5f);
	CurrentSaccadeY = FMath::FInterpTo(CurrentSaccadeY, TargetSaccadeY, DeltaSeconds, InterpSpeed * 1.5f);
}

void AMetaTeacherGazeController::ApplyEyeModifyCurves()
{
	float EyeLeft = FMath::Clamp(CurrentEyeLookLeft - CurrentSaccadeX, 0.0f, 1.0f);
	float EyeRight = FMath::Clamp(CurrentEyeLookRight + CurrentSaccadeX, 0.0f, 1.0f);
	float EyeDown = FMath::Clamp(CurrentEyeLookDown - CurrentSaccadeY, 0.0f, 1.0f);
	float EyeUp = FMath::Clamp(CurrentEyeLookUp + CurrentSaccadeY, 0.0f, 1.0f);

	if (bDebugForceEyePulse)
	{
		const float Wave = 0.5f + 0.5f * FMath::Sin(PlaybackTime * 2.6f);
		EyeLeft = 0.0f;
		EyeRight = 0.0f;
		EyeDown = FMath::Lerp(0.0f, 1.0f, Wave);
		EyeUp = FMath::Lerp(1.0f, 0.0f, Wave);
	}

	const float InLeft = bDebugForceEyePulse ? EyeRight : FMath::Clamp(EyeConvergence * GazeStrength + EyeRight, 0.0f, 1.0f);
	const float InRight = bDebugForceEyePulse ? EyeLeft : FMath::Clamp(EyeConvergence * GazeStrength + EyeLeft, 0.0f, 1.0f);
	const float OutLeft = FMath::Clamp(EyeLeft, 0.0f, 1.0f);
	const float OutRight = FMath::Clamp(EyeRight, 0.0f, 1.0f);
	const float ControlYaw = bDebugForceEyePulse
		? FMath::Sin(PlaybackTime * 2.6f)
		: FMath::Clamp(CurrentEyeYawDeg / FMath::Max(1.0f, MaxEyeBoneYawDeg), -1.0f, 1.0f);
	const float ControlPitch = bDebugForceEyePulse
		? 0.0f
		: FMath::Clamp(-CurrentEyePitchDeg / FMath::Max(1.0f, MaxEyeBonePitchDeg), -1.0f, 1.0f);

	bool bAnyVariableWritten = false;
	if (bDriveAnimInstanceVariables)
	{
		bAnyVariableWritten =
			SetAnimInstanceFloatVariable(TEXT("EyeLookInLeftAlpha"), InLeft) |
			SetAnimInstanceFloatVariable(TEXT("EyeLookInRightAlpha"), InRight) |
			SetAnimInstanceFloatVariable(TEXT("EyeLookOutLeftAlpha"), OutLeft) |
			SetAnimInstanceFloatVariable(TEXT("EyeLookOutRightAlpha"), OutRight) |
			SetAnimInstanceFloatVariable(TEXT("EyeLookDownLeftAlpha"), EyeDown) |
			SetAnimInstanceFloatVariable(TEXT("EyeLookDownRightAlpha"), EyeDown) |
			SetAnimInstanceFloatVariable(TEXT("EyeLookUpLeftAlpha"), EyeUp) |
			SetAnimInstanceFloatVariable(TEXT("EyeLookUpRightAlpha"), EyeUp);
	}

	bool bAnyNodeWritten = false;
	if (bDriveModifyCurveNode)
	{
		bAnyNodeWritten =
			SetModifyCurveValue(TEXT("Eye Look In Left"), InLeft) |
			SetModifyCurveValue(TEXT("Eye Look In Right"), InRight) |
			SetModifyCurveValue(TEXT("Eye Look Out Left"), OutLeft) |
			SetModifyCurveValue(TEXT("Eye Look Out Right"), OutRight) |
			SetModifyCurveValue(TEXT("Eye Look Down Left"), EyeDown) |
			SetModifyCurveValue(TEXT("Eye Look Down Right"), EyeDown) |
			SetModifyCurveValue(TEXT("Eye Look Up Left"), EyeUp) |
			SetModifyCurveValue(TEXT("Eye Look Up Right"), EyeUp);

		bAnyNodeWritten =
			SetModifyCurveValue(TEXT("eyeLookInLeft"), InLeft) |
			SetModifyCurveValue(TEXT("eyeLookInRight"), InRight) |
			SetModifyCurveValue(TEXT("eyeLookOutLeft"), OutLeft) |
			SetModifyCurveValue(TEXT("eyeLookOutRight"), OutRight) |
			SetModifyCurveValue(TEXT("eyeLookDownLeft"), EyeDown) |
			SetModifyCurveValue(TEXT("eyeLookDownRight"), EyeDown) |
			SetModifyCurveValue(TEXT("eyeLookUpLeft"), EyeUp) |
			SetModifyCurveValue(TEXT("eyeLookUpRight"), EyeUp) |
			SetModifyCurveValue(TEXT("EyeLookInLeft"), InLeft) |
			SetModifyCurveValue(TEXT("EyeLookInRight"), InRight) |
			SetModifyCurveValue(TEXT("EyeLookOutLeft"), OutLeft) |
			SetModifyCurveValue(TEXT("EyeLookOutRight"), OutRight) |
			SetModifyCurveValue(TEXT("EyeLookDownLeft"), EyeDown) |
			SetModifyCurveValue(TEXT("EyeLookDownRight"), EyeDown) |
			SetModifyCurveValue(TEXT("EyeLookUpLeft"), EyeUp) |
			SetModifyCurveValue(TEXT("EyeLookUpRight"), EyeUp) |
			bAnyNodeWritten;

		// XiaoWa's face mesh exposes eye motion as morph curves with these exact names.
		// Driving them inside the AnimBP avoids SetMorphTarget being overwritten by pose evaluation.
		bAnyNodeWritten =
			SetModifyCurveValue(TEXT("CTRL_expressions_eyeLookLeftL"), OutLeft) |
			SetModifyCurveValue(TEXT("CTRL_expressions_eyeLookLeftR"), OutLeft) |
			SetModifyCurveValue(TEXT("CTRL_expressions_eyeLookRightL"), OutRight) |
			SetModifyCurveValue(TEXT("CTRL_expressions_eyeLookRightR"), OutRight) |
			SetModifyCurveValue(TEXT("CTRL_expressions_eyeLookDownL"), EyeDown) |
			SetModifyCurveValue(TEXT("CTRL_expressions_eyeLookDownR"), EyeDown) |
			SetModifyCurveValue(TEXT("CTRL_expressions_eyeLookUpL"), EyeUp) |
			SetModifyCurveValue(TEXT("CTRL_expressions_eyeLookUpR"), EyeUp) |
			SetModifyCurveValue(TEXT("CTRL_expressions_eyeParallelLookDirection"), ControlYaw, false) |
			SetModifyCurveValue(TEXT("CTRL_expressions.eyeLookLeftL"), OutLeft) |
			SetModifyCurveValue(TEXT("CTRL_expressions.eyeLookLeftR"), OutLeft) |
			SetModifyCurveValue(TEXT("CTRL_expressions.eyeLookRightL"), OutRight) |
			SetModifyCurveValue(TEXT("CTRL_expressions.eyeLookRightR"), OutRight) |
			SetModifyCurveValue(TEXT("CTRL_expressions.eyeLookDownL"), EyeDown) |
			SetModifyCurveValue(TEXT("CTRL_expressions.eyeLookDownR"), EyeDown) |
			SetModifyCurveValue(TEXT("CTRL_expressions.eyeLookUpL"), EyeUp) |
			SetModifyCurveValue(TEXT("CTRL_expressions.eyeLookUpR"), EyeUp) |
			SetModifyCurveValue(TEXT("CTRL_expressions.eyeParallelLookDirection"), ControlYaw, false) |
			SetModifyCurveValue(TEXT("head_lod0_mesh__eye_lookLeft_L"), OutLeft) |
			SetModifyCurveValue(TEXT("head_lod0_mesh__eye_lookLeft_R"), OutLeft) |
			SetModifyCurveValue(TEXT("cartilage_lod0_mesh__eye_lookLeft_L"), OutLeft) |
			SetModifyCurveValue(TEXT("cartilage_lod0_mesh__eye_lookLeft_R"), OutLeft) |
			SetModifyCurveValue(TEXT("head_lod0_mesh__eye_lookRight_L"), OutRight) |
			SetModifyCurveValue(TEXT("head_lod0_mesh__eye_lookRight_R"), OutRight) |
			SetModifyCurveValue(TEXT("cartilage_lod0_mesh__eye_lookRight_L"), OutRight) |
			SetModifyCurveValue(TEXT("cartilage_lod0_mesh__eye_lookRight_R"), OutRight) |
			SetModifyCurveValue(TEXT("head_lod0_mesh__eye_lookDown_L"), EyeDown) |
			SetModifyCurveValue(TEXT("head_lod0_mesh__eye_lookDown_R"), EyeDown) |
			SetModifyCurveValue(TEXT("cartilage_lod0_mesh__eye_lookDown_L"), EyeDown) |
			SetModifyCurveValue(TEXT("cartilage_lod0_mesh__eye_lookDown_R"), EyeDown) |
			SetModifyCurveValue(TEXT("head_lod0_mesh__eye_lookUp_L"), EyeUp) |
			SetModifyCurveValue(TEXT("head_lod0_mesh__eye_lookUp_R"), EyeUp) |
			SetModifyCurveValue(TEXT("cartilage_lod0_mesh__eye_lookUp_L"), EyeUp) |
			SetModifyCurveValue(TEXT("cartilage_lod0_mesh__eye_lookUp_R"), EyeUp) |
			bAnyNodeWritten;

		bAnyNodeWritten =
			SetModifyCurveValue(TEXT("CTRL_L_eye.tx"), ControlYaw, false) |
			SetModifyCurveValue(TEXT("CTRL_R_eye.tx"), ControlYaw, false) |
			SetModifyCurveValue(TEXT("CTRL_L_eye.ty"), ControlPitch, false) |
			SetModifyCurveValue(TEXT("CTRL_R_eye.ty"), ControlPitch, false) |
			SetModifyCurveValue(TEXT("CTRL_C_eye_parallelLook.ty"), ControlPitch, false) |
			SetModifyCurveValue(TEXT("CTRL_expressions_lookAtSwitch"), 1.0f) |
			SetModifyCurveValue(TEXT("CTRL_expressions.lookAtSwitch"), 1.0f) |
			bAnyNodeWritten;
	}

	// MetaHuman-style faces evaluate a post-process ControlRig after the main
	// Face AnimBP. Writing the post-process controls keeps gaze from being
	// overwritten by RigLogic / face post-process evaluation.
	const bool bAnyPostProcessEyeWritten =
		SetPostProcessControlRigFloat(TEXT("CTRL_expressions_eyeLookLeftL"), OutLeft) |
		SetPostProcessControlRigFloat(TEXT("CTRL_expressions_eyeLookLeftR"), OutLeft) |
		SetPostProcessControlRigFloat(TEXT("CTRL_expressions_eyeLookRightL"), OutRight) |
		SetPostProcessControlRigFloat(TEXT("CTRL_expressions_eyeLookRightR"), OutRight) |
		SetPostProcessControlRigFloat(TEXT("CTRL_expressions_eyeLookDownL"), EyeDown) |
		SetPostProcessControlRigFloat(TEXT("CTRL_expressions_eyeLookDownR"), EyeDown) |
		SetPostProcessControlRigFloat(TEXT("CTRL_expressions_eyeLookUpL"), EyeUp) |
		SetPostProcessControlRigFloat(TEXT("CTRL_expressions_eyeLookUpR"), EyeUp) |
		SetPostProcessControlRigFloat(TEXT("CTRL_expressions_eyeParallelLookDirection"), ControlYaw, false);
	const bool bAnyPostProcessEyeRotatorWritten =
		SetPostProcessControlRigRotator(TEXT("CTRL_L_eye"), FRotator(ControlPitch * 25.0f, ControlYaw * 25.0f, 0.0f)) |
		SetPostProcessControlRigRotator(TEXT("CTRL_R_eye"), FRotator(ControlPitch * 25.0f, ControlYaw * 25.0f, 0.0f));
	const bool bPostProcessLookAtSwitchWritten =
		SetPostProcessControlRigFloat(TEXT("CTRL_expressions_lookAtSwitch"), 1.0f);
	const bool bAnyPostProcessRigWritten = bAnyPostProcessEyeWritten || bAnyPostProcessEyeRotatorWritten || bPostProcessLookAtSwitchWritten;

	if (bAnyPostProcessEyeWritten)
	{
		ShowDebugMessage(FString::Printf(TEXT("MetaTeacherGaze: writing PostProcess ControlRig eyes L %.2f R %.2f"), OutLeft, OutRight), FColor::Green);
	}
	else if (bAnyPostProcessEyeRotatorWritten)
	{
		ShowDebugMessage(FString::Printf(TEXT("MetaTeacherGaze: writing PostProcess eye rot yaw %.2f"), ControlYaw * 25.0f), FColor::Green);
	}
	else if (bPostProcessLookAtSwitchWritten)
	{
		ShowDebugMessage(TEXT("MetaTeacherGaze: PostProcess lookAt switch only; eye controls not found"), FColor::Yellow);
	}
	else if (bAnyVariableWritten)
	{
		ShowDebugMessage(FString::Printf(TEXT("MetaTeacherGaze: writing AnimBP eye vars L %.2f R %.2f"), OutLeft, OutRight), FColor::Green);
	}
	else if (bAnyNodeWritten)
	{
		ShowDebugMessage(TEXT("MetaTeacherGaze: node write only; AnimBP vars not connected"), FColor::Yellow);
	}
	else
	{
		ShowDebugMessage(TEXT("MetaTeacherGaze: AnimBP eye variables not found"), FColor::Red);
	}
}

void AMetaTeacherGazeController::UpdateEyeBoneVariables()
{
	const float SaccadeDenominator = FMath::Max(KINDA_SMALL_NUMBER, MicroSaccadeAmount);
	const float SaccadeYawDeg = (CurrentSaccadeX / SaccadeDenominator) * EyeBoneMicroSaccadeYawDeg;
	const float SaccadePitchDeg = (CurrentSaccadeY / SaccadeDenominator) * EyeBoneMicroSaccadePitchDeg;
	const bool bUseCenteredEyeContact =
		bForceEyeBoneMode || TargetActorNameContains.Contains(TEXT("BP_teacher_1"));

	float OutputEyeYawDeg = bUseCenteredEyeContact ? SaccadeYawDeg : CurrentEyeYawDeg + SaccadeYawDeg;
	float OutputEyePitchDeg = bUseCenteredEyeContact ? SaccadePitchDeg + 0.9f : CurrentEyePitchDeg + SaccadePitchDeg;
	OutputEyeYawDeg = FMath::Clamp(OutputEyeYawDeg, -MaxEyeBoneYawDeg, MaxEyeBoneYawDeg);
	OutputEyePitchDeg = FMath::Clamp(OutputEyePitchDeg, -MaxEyeBonePitchDeg, MaxEyeBonePitchDeg);

	if (bDebugForceEyePulse)
	{
		OutputEyeYawDeg = 0.0f;
		OutputEyePitchDeg = FMath::Sin(PlaybackTime * 2.4f) * 18.0f;
	}

	bool bWroteAny =
		SetAnimInstanceFloatVariable(TEXT("EyeYawDeg"), OutputEyeYawDeg, false) |
		SetAnimInstanceFloatVariable(TEXT("EyePitchDeg"), OutputEyePitchDeg, false) |
		SetAnimInstanceFloatVariable(TEXT("EyeRollDeg"), 0.0f, false);

	USkeletalMeshComponent* FaceComponent = CachedFaceComponent.Get();
	UAnimInstance* PostProcessInstance = IsValid(FaceComponent) ? FaceComponent->GetPostProcessInstance() : nullptr;
	if (IsValid(PostProcessInstance))
	{
		if (FNumericProperty* YawProperty = FindMetaTeacherFloatingPointAnimProperty(PostProcessInstance, TEXT("EyeYawDeg")))
		{
			YawProperty->SetFloatingPointPropertyValue(YawProperty->ContainerPtrToValuePtr<void>(PostProcessInstance), OutputEyeYawDeg);
			bWroteAny = true;
		}
		if (FNumericProperty* PitchProperty = FindMetaTeacherFloatingPointAnimProperty(PostProcessInstance, TEXT("EyePitchDeg")))
		{
			PitchProperty->SetFloatingPointPropertyValue(PitchProperty->ContainerPtrToValuePtr<void>(PostProcessInstance), OutputEyePitchDeg);
			bWroteAny = true;
		}
		if (FNumericProperty* RollProperty = FindMetaTeacherFloatingPointAnimProperty(PostProcessInstance, TEXT("EyeRollDeg")))
		{
			RollProperty->SetFloatingPointPropertyValue(RollProperty->ContainerPtrToValuePtr<void>(PostProcessInstance), 0.0);
			bWroteAny = true;
		}
	}

	if (bWroteAny)
	{
		ShowDebugMessage(
			FString::Printf(TEXT("MetaTeacherGaze: writing PostProcess eye bone vars yaw %.2f pitch %.2f"), OutputEyeYawDeg, OutputEyePitchDeg),
			FColor::Green);
	}
	else
	{
		ShowDebugMessage(TEXT("MetaTeacherGaze: eye bone vars not found"), FColor::Yellow);
	}
}

bool AMetaTeacherGazeController::GetEyeOrigin(FVector& OutEyeOrigin) const
{
	USkeletalMeshComponent* FaceComponent = CachedFaceComponent.Get();
	if (!IsValid(FaceComponent))
	{
		return false;
	}

	const bool bHasLeftEye = FaceComponent->DoesSocketExist(LeftEyeBoneName);
	const bool bHasRightEye = FaceComponent->DoesSocketExist(RightEyeBoneName);
	if (bHasLeftEye && bHasRightEye)
	{
		const FTransform LeftEyeTransform = FaceComponent->GetSocketTransform(LeftEyeBoneName, RTS_World);
		const FTransform RightEyeTransform = FaceComponent->GetSocketTransform(RightEyeBoneName, RTS_World);
		OutEyeOrigin = (LeftEyeTransform.GetLocation() + RightEyeTransform.GetLocation()) * 0.5f;
		return true;
	}

	OutEyeOrigin = FaceComponent->GetComponentLocation();
	return true;
}

bool AMetaTeacherGazeController::SetModifyCurveValue(const FName& CurveName, float Value, bool bClampToUnitRange)
{
	USkeletalMeshComponent* FaceComponent = CachedFaceComponent.Get();
	if (!IsValid(FaceComponent))
	{
		return false;
	}

	const float CurveValue = bClampToUnitRange ? FMath::Clamp(Value, 0.0f, 1.0f) : Value;
	bool bWroteAny = false;

	UAnimInstance* AnimInstance = FaceComponent->GetAnimInstance();
	if (!IsValid(AnimInstance))
	{
		return false;
	}

	for (TFieldIterator<FStructProperty> It(AnimInstance->GetClass()); It; ++It)
	{
		FStructProperty* StructProperty = *It;
		if (!StructProperty || StructProperty->Struct != FAnimNode_ModifyCurve::StaticStruct())
		{
			continue;
		}

		FAnimNode_ModifyCurve* ModifyCurveNode = StructProperty->ContainerPtrToValuePtr<FAnimNode_ModifyCurve>(AnimInstance);
		if (!ModifyCurveNode)
		{
			continue;
		}

		ModifyCurveNode->CurveMap.FindOrAdd(CurveName) = CurveValue;
		bWroteAny = true;
		for (int32 Index = 0; Index < ModifyCurveNode->CurveNames.Num(); ++Index)
		{
			if (ModifyCurveNode->CurveNames[Index] == CurveName)
			{
				if (ModifyCurveNode->CurveValues.IsValidIndex(Index))
				{
					ModifyCurveNode->CurveValues[Index] = CurveValue;
				}
				break;
			}
		}
	}

	return bWroteAny;
}

bool AMetaTeacherGazeController::SetPostProcessControlRigFloat(const FName& ControlName, float Value, bool bClampToUnitRange)
{
	USkeletalMeshComponent* FaceComponent = CachedFaceComponent.Get();
	if (!IsValid(FaceComponent) || ControlName.IsNone())
	{
		return false;
	}

	UAnimInstance* PostProcessInstance = FaceComponent->GetPostProcessInstance();
	if (!IsValid(PostProcessInstance))
	{
		return false;
	}

	const float ControlValue = bClampToUnitRange ? FMath::Clamp(Value, 0.0f, 1.0f) : Value;
	bool bWroteAny = false;

	for (TFieldIterator<FStructProperty> It(PostProcessInstance->GetClass()); It; ++It)
	{
		FStructProperty* StructProperty = *It;
		if (!StructProperty || StructProperty->Struct != FAnimNode_ControlRig::StaticStruct())
		{
			continue;
		}

		FAnimNode_ControlRig* ControlRigNode = StructProperty->ContainerPtrToValuePtr<FAnimNode_ControlRig>(PostProcessInstance);
		if (!ControlRigNode)
		{
			continue;
		}

		UControlRig* ControlRig = ControlRigNode->GetControlRig();
		if (!IsValid(ControlRig) || !ControlRig->FindControl(ControlName))
		{
			continue;
		}

		ControlRig->SetControlValue<float>(
			ControlName,
			ControlValue,
			false,
			FRigControlModifiedContext(),
			false,
			false,
			false);
		bWroteAny = true;
	}

	return bWroteAny;
}

bool AMetaTeacherGazeController::SetPostProcessControlRigRotator(const FName& ControlName, const FRotator& Rotator)
{
	USkeletalMeshComponent* FaceComponent = CachedFaceComponent.Get();
	if (!IsValid(FaceComponent) || ControlName.IsNone())
	{
		return false;
	}

	UAnimInstance* PostProcessInstance = FaceComponent->GetPostProcessInstance();
	if (!IsValid(PostProcessInstance))
	{
		return false;
	}

	bool bWroteAny = false;

	for (TFieldIterator<FStructProperty> It(PostProcessInstance->GetClass()); It; ++It)
	{
		FStructProperty* StructProperty = *It;
		if (!StructProperty || StructProperty->Struct != FAnimNode_ControlRig::StaticStruct())
		{
			continue;
		}

		FAnimNode_ControlRig* ControlRigNode = StructProperty->ContainerPtrToValuePtr<FAnimNode_ControlRig>(PostProcessInstance);
		if (!ControlRigNode)
		{
			continue;
		}

		UControlRig* ControlRig = ControlRigNode->GetControlRig();
		if (!IsValid(ControlRig) || !ControlRig->FindControl(ControlName))
		{
			continue;
		}

		ControlRig->SetControlValue<FRotator>(
			ControlName,
			Rotator,
			false,
			FRigControlModifiedContext(),
			false,
			false,
			false);
		bWroteAny = true;
	}

	return bWroteAny;
}

FAnimNode_ModifyCurve* AMetaTeacherGazeController::FindModifyCurveNode() const
{
	USkeletalMeshComponent* FaceComponent = CachedFaceComponent.Get();
	if (!IsValid(FaceComponent))
	{
		return nullptr;
	}

	UAnimInstance* AnimInstance = FaceComponent->GetAnimInstance();
	if (!IsValid(AnimInstance))
	{
		return nullptr;
	}

	for (TFieldIterator<FStructProperty> It(AnimInstance->GetClass()); It; ++It)
	{
		FStructProperty* StructProperty = *It;
		if (StructProperty && StructProperty->Struct == FAnimNode_ModifyCurve::StaticStruct())
		{
			return StructProperty->ContainerPtrToValuePtr<FAnimNode_ModifyCurve>(AnimInstance);
		}
	}

	return nullptr;
}

bool AMetaTeacherGazeController::SetAnimInstanceFloatVariable(const FName& VariableName, float Value, bool bClampToUnitRange)
{
	USkeletalMeshComponent* FaceComponent = CachedFaceComponent.Get();
	return SetAnimInstanceFloatVariable(FaceComponent, VariableName, Value, bClampToUnitRange);
}

bool AMetaTeacherGazeController::SetAnimInstanceFloatVariable(USkeletalMeshComponent* MeshComponent, const FName& VariableName, float Value, bool bClampToUnitRange) const
{
	if (!IsValid(MeshComponent))
	{
		return false;
	}

	UAnimInstance* AnimInstance = MeshComponent->GetAnimInstance();
	if (!IsValid(AnimInstance))
	{
		return false;
	}

	FNumericProperty* FloatProperty = FindMetaTeacherFloatingPointAnimProperty(AnimInstance, VariableName);
	if (!FloatProperty)
	{
		return false;
	}

	FloatProperty->SetFloatingPointPropertyValue(
		FloatProperty->ContainerPtrToValuePtr<void>(AnimInstance),
		static_cast<double>(bClampToUnitRange ? FMath::Clamp(Value, 0.0f, 1.0f) : Value));
	return true;
}

void AMetaTeacherGazeController::ShowDebugMessage(const FString& Message, const FColor& Color)
{
	if (!bShowDebugMessages || !GEngine)
	{
		return;
	}

	UWorld* World = GetWorld();
	const float Now = World ? World->GetTimeSeconds() : PlaybackTime;
	if (Now - LastDebugMessageTime < 0.5f)
	{
		return;
	}

	LastDebugMessageTime = Now;
	GEngine->AddOnScreenDebugMessage(
		reinterpret_cast<uint64>(this),
		0.6f,
		Color,
		Message);
}

void AMetaTeacherGazeController::WriteRuntimeProbe()
{
	bRuntimeProbeWritten = true;

	AActor* TargetActor = CachedTargetActor.Get();
	if (!IsValid(TargetActor))
	{
		return;
	}

	TArray<FString> Lines;
	Lines.Add(TEXT("MetaTeacherGaze runtime probe"));
	Lines.Add(FString::Printf(TEXT("TargetActorName=%s"), *TargetActor->GetName()));
	Lines.Add(FString::Printf(TEXT("TargetActorLabel=%s"), *TargetActor->GetActorLabel()));
	Lines.Add(FString::Printf(TEXT("CachedFaceComponent=%s"), *GetNameSafe(CachedFaceComponent.Get())));
	Lines.Add(FString::Printf(TEXT("CachedBodyComponent=%s"), *GetNameSafe(CachedBodyComponent.Get())));

	const TArray<FName> ProbeMorphs = {
		TEXT("head_lod0_mesh__eye_lookLeft_L"),
		TEXT("head_lod0_mesh__eye_lookRight_L"),
		TEXT("head_lod0_mesh__eye_lookUp_L"),
		TEXT("head_lod0_mesh__eye_lookDown_L"),
		TEXT("cartilage_lod0_mesh__eye_lookLeft_L"),
		TEXT("cartilage_lod0_mesh__eye_lookRight_L"),
		TEXT("eyeLeft_lod0_mesh__eye_pupilWide_L"),
		TEXT("eyeRight_lod0_mesh__eye_pupilWide_R")
	};

	TArray<USkeletalMeshComponent*> MeshComponents;
	TargetActor->GetComponents<USkeletalMeshComponent>(MeshComponents);
	for (USkeletalMeshComponent* MeshComponent : MeshComponents)
	{
		if (!IsValid(MeshComponent))
		{
			continue;
		}

		UAnimInstance* AnimInstance = MeshComponent->GetAnimInstance();
		UAnimInstance* PostProcessInstance = MeshComponent->GetPostProcessInstance();
		Lines.Add(FString::Printf(
			TEXT("Component=%s Mesh=%s AnimClass=%s PostProcessClass=%s"),
			*MeshComponent->GetName(),
			*GetPathNameSafe(MeshComponent->GetSkeletalMeshAsset()),
			AnimInstance ? *GetPathNameSafe(AnimInstance->GetClass()) : TEXT("None"),
			PostProcessInstance ? *GetPathNameSafe(PostProcessInstance->GetClass()) : TEXT("None")));

		for (const FName& MorphName : ProbeMorphs)
		{
			if (MeshComponent->FindMorphTarget(MorphName))
			{
				Lines.Add(FString::Printf(TEXT("  MorphFound=%s"), *MorphName.ToString()));
			}
		}
	}

	AppendPostProcessControlRigProbe(Lines);

	const FString OutputDir = FPaths::ProjectSavedDir() / TEXT("MetaTeacher");
	IFileManager::Get().MakeDirectory(*OutputDir, true);
	const FString OutputPath = OutputDir / TEXT("gaze_runtime_probe.txt");
	FFileHelper::SaveStringArrayToFile(Lines, *OutputPath);
}

void AMetaTeacherGazeController::AppendPostProcessControlRigProbe(TArray<FString>& Lines) const
{
	USkeletalMeshComponent* FaceComponent = CachedFaceComponent.Get();
	if (!IsValid(FaceComponent))
	{
		Lines.Add(TEXT("PostProcessProbe=FaceComponentInvalid"));
		return;
	}

	UAnimInstance* PostProcessInstance = FaceComponent->GetPostProcessInstance();
	if (!IsValid(PostProcessInstance))
	{
		Lines.Add(TEXT("PostProcessProbe=PostProcessInstanceNone"));
		return;
	}

	Lines.Add(FString::Printf(TEXT("PostProcessProbe=Class %s"), *GetPathNameSafe(PostProcessInstance->GetClass())));
	int32 RigNodeCount = 0;
	int32 MatchedControlCount = 0;

	for (TFieldIterator<FStructProperty> It(PostProcessInstance->GetClass()); It; ++It)
	{
		FStructProperty* StructProperty = *It;
		if (!StructProperty || StructProperty->Struct != FAnimNode_ControlRig::StaticStruct())
		{
			continue;
		}

		++RigNodeCount;
		FAnimNode_ControlRig* ControlRigNode = StructProperty->ContainerPtrToValuePtr<FAnimNode_ControlRig>(PostProcessInstance);
		UControlRig* ControlRig = ControlRigNode ? ControlRigNode->GetControlRig() : nullptr;
		Lines.Add(FString::Printf(
			TEXT("  ControlRigNode=%s Rig=%s Class=%s"),
			*StructProperty->GetName(),
			*GetNameSafe(ControlRig),
			ControlRig ? *GetPathNameSafe(ControlRig->GetClass()) : TEXT("None")));

		if (!IsValid(ControlRig))
		{
			continue;
		}

		TArray<FRigControlElement*> Controls;
		ControlRig->GetControlsInOrder(Controls);
		Lines.Add(FString::Printf(TEXT("  ControlCount=%d"), Controls.Num()));
		for (FRigControlElement* Control : Controls)
		{
			if (!Control)
			{
				continue;
			}

			const FString ControlName = Control->GetKey().Name.ToString();
			if (ControlName.Contains(TEXT("eye"), ESearchCase::IgnoreCase) ||
				ControlName.Contains(TEXT("look"), ESearchCase::IgnoreCase) ||
				ControlName.Contains(TEXT("CTRL_L"), ESearchCase::CaseSensitive) ||
				ControlName.Contains(TEXT("CTRL_R"), ESearchCase::CaseSensitive))
			{
				Lines.Add(FString::Printf(TEXT("    Control=%s"), *ControlName));
				++MatchedControlCount;
				if (MatchedControlCount >= 160)
				{
					Lines.Add(TEXT("    ... control list truncated"));
					return;
				}
			}
		}
	}

	Lines.Add(FString::Printf(TEXT("PostProcessProbe=RigNodeCount %d MatchedEyeLookControls %d"), RigNodeCount, MatchedControlCount));
}

void AMetaTeacherGazeController::ApplyEyeMorphTargets()
{
	float EyeLookDown = CurrentEyeLookDown;
	float EyeLookUp = CurrentEyeLookUp;
	float EyeLookLeft = CurrentEyeLookLeft;
	float EyeLookRight = CurrentEyeLookRight;

	if (bDebugForceEyePulse)
	{
		const float Wave = 0.5f + 0.5f * FMath::Sin(PlaybackTime * 2.6f);
		EyeLookLeft = FMath::Lerp(0.0f, 1.0f, Wave);
		EyeLookRight = FMath::Lerp(1.0f, 0.0f, Wave);
		EyeLookDown = 0.0f;
		EyeLookUp = 0.0f;
	}

	ApplyMorphTargetVariants({
		TEXT("head_lod0_mesh__eye_lookDown_L"),
		TEXT("cartilage_lod0_mesh__eye_lookDown_L"),
		TEXT("eyeLookDownLeft"),
		TEXT("EyeLookDownLeft"),
		TEXT("Eye Look Down Left")
	}, EyeLookDown);
	ApplyMorphTargetVariants({
		TEXT("head_lod0_mesh__eye_lookDown_R"),
		TEXT("cartilage_lod0_mesh__eye_lookDown_R"),
		TEXT("eyeLookDownRight"),
		TEXT("EyeLookDownRight"),
		TEXT("Eye Look Down Right")
	}, EyeLookDown);
	ApplyMorphTargetVariants({
		TEXT("head_lod0_mesh__eye_lookUp_L"),
		TEXT("cartilage_lod0_mesh__eye_lookUp_L"),
		TEXT("eyeLookUpLeft"),
		TEXT("EyeLookUpLeft"),
		TEXT("Eye Look Up Left")
	}, EyeLookUp);
	ApplyMorphTargetVariants({
		TEXT("head_lod0_mesh__eye_lookUp_R"),
		TEXT("cartilage_lod0_mesh__eye_lookUp_R"),
		TEXT("eyeLookUpRight"),
		TEXT("EyeLookUpRight"),
		TEXT("Eye Look Up Right")
	}, EyeLookUp);

	ApplyMorphTargetVariants({
		TEXT("head_lod0_mesh__eye_lookRight_L"),
		TEXT("cartilage_lod0_mesh__eye_lookRight_L"),
		TEXT("eyeLookInLeft"),
		TEXT("EyeLookInLeft"),
		TEXT("Eye Look In Left")
	}, EyeLookRight);
	ApplyMorphTargetVariants({
		TEXT("head_lod0_mesh__eye_lookLeft_L"),
		TEXT("cartilage_lod0_mesh__eye_lookLeft_L"),
		TEXT("eyeLookOutLeft"),
		TEXT("EyeLookOutLeft"),
		TEXT("Eye Look Out Left")
	}, EyeLookLeft);
	ApplyMorphTargetVariants({
		TEXT("head_lod0_mesh__eye_lookLeft_R"),
		TEXT("cartilage_lod0_mesh__eye_lookLeft_R"),
		TEXT("eyeLookInRight"),
		TEXT("EyeLookInRight"),
		TEXT("Eye Look In Right")
	}, EyeLookLeft);
	ApplyMorphTargetVariants({
		TEXT("head_lod0_mesh__eye_lookRight_R"),
		TEXT("cartilage_lod0_mesh__eye_lookRight_R"),
		TEXT("eyeLookOutRight"),
		TEXT("EyeLookOutRight"),
		TEXT("Eye Look Out Right")
	}, EyeLookRight);
}

void AMetaTeacherGazeController::ApplyNeutralEyeRelax()
{
	if (NeutralEyeRelaxAmount <= 0.0f)
	{
		return;
	}

	ApplyMorphTargetVariants({
		TEXT("head_lod0_mesh__eye_relax_L"),
		TEXT("cartilage_lod0_mesh__eye_relax_L"),
		TEXT("eyeRelaxLeft"),
		TEXT("EyeRelaxLeft")
	}, NeutralEyeRelaxAmount);
	ApplyMorphTargetVariants({
		TEXT("head_lod0_mesh__eye_relax_R"),
		TEXT("cartilage_lod0_mesh__eye_relax_R"),
		TEXT("eyeRelaxRight"),
		TEXT("EyeRelaxRight")
	}, NeutralEyeRelaxAmount);
}

void AMetaTeacherGazeController::ApplyMorphTargetVariants(const TArray<FName>& Names, float Value)
{
	AActor* TargetActor = CachedTargetActor.Get();
	if (!IsValid(TargetActor))
	{
		return;
	}

	const float ClampedValue = FMath::Clamp(Value, 0.0f, 1.0f);

	TArray<USkeletalMeshComponent*> MeshComponents;
	TargetActor->GetComponents<USkeletalMeshComponent>(MeshComponents);
	bool bWroteAny = false;
	for (USkeletalMeshComponent* MeshComponent : MeshComponents)
	{
		if (!IsValid(MeshComponent))
		{
			continue;
		}

		for (const FName& Name : Names)
		{
			if (MeshComponent->FindMorphTarget(Name))
			{
				MeshComponent->SetMorphTarget(Name, ClampedValue, false);
				bWroteAny = true;
			}
		}
	}

	if (bShowDebugMessages && bWroteAny && ClampedValue > 0.01f)
	{
		ShowDebugMessage(
			FString::Printf(TEXT("MetaTeacherGaze: wrote eye morph %.2f"), ClampedValue),
			FColor::Green);
	}
}

float AMetaTeacherGazeController::ApplyNeutralDeadZone(float Value) const
{
	const float DeadZone = FMath::Max(0.0f, NeutralDeadZoneDeg);
	const float AbsValue = FMath::Abs(Value);
	if (AbsValue <= DeadZone)
	{
		return 0.0f;
	}

	return FMath::Sign(Value) * (AbsValue - DeadZone);
}
