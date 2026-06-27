#include "TeacherEyeMotionPlayerComponent.h"

#include "Animation/AnimInstance.h"
#include "Components/SkeletalMeshComponent.h"
#include "Dom/JsonObject.h"
#include "Engine/Engine.h"
#include "Engine/World.h"
#include "Misc/FileHelper.h"
#include "Serialization/JsonReader.h"
#include "Serialization/JsonSerializer.h"
#include "UObject/UnrealType.h"

UTeacherEyeMotionPlayerComponent::UTeacherEyeMotionPlayerComponent()
{
	PrimaryComponentTick.bCanEverTick = true;
	PrimaryComponentTick.TickGroup = TG_PostUpdateWork;
}

void UTeacherEyeMotionPlayerComponent::BeginPlay()
{
	Super::BeginPlay();

	CachedFaceComponent = FindOwnerFaceComponent();

	if (bAutoLoadDefaultOnBeginPlay && !DefaultEyeMotionPath.IsEmpty())
	{
		if (LoadEyeMotionCurvesFromFile(DefaultEyeMotionPath) && bAutoStartOnBeginPlay)
		{
			StartEyeMotion();
		}
	}
}

void UTeacherEyeMotionPlayerComponent::TickComponent(float DeltaTime, ELevelTick TickType, FActorComponentTickFunction* ThisTickFunction)
{
	Super::TickComponent(DeltaTime, TickType, ThisTickFunction);

	if (!bIsPlaying || Frames.Num() == 0)
	{
		DrivePostProcessAnimInstanceVariables();
		return;
	}

	PlaybackTimeSec += DeltaTime;

	if (DurationSec > 0.0f && PlaybackTimeSec > DurationSec)
	{
		if (bLoopPlayback)
		{
			PlaybackTimeSec = FMath::Fmod(PlaybackTimeSec, DurationSec);
		}
		else
		{
			PlaybackTimeSec = DurationSec;
			bIsPlaying = false;
		}
	}

	EvaluateAtTime(PlaybackTimeSec);
	DrivePostProcessAnimInstanceVariables();
}

bool UTeacherEyeMotionPlayerComponent::LoadEyeMotionCurvesFromFile(const FString& FilePath)
{
	Frames.Reset();
	Warnings.Reset();
	Fps = 60.0f;
	DurationSec = 0.0f;
	PlaybackTimeSec = 0.0f;
	bIsPlaying = false;
	CurrentEyeYawDeg = 0.0f;
	CurrentEyePitchDeg = 0.0f;
	CurrentEyeRollDeg = 0.0f;

	FString JsonText;
	if (!FFileHelper::LoadFileToString(JsonText, *FilePath))
	{
		Warnings.Add(FString::Printf(TEXT("Failed to read eye motion JSON: %s"), *FilePath));
		ShowDebugMessage(Warnings.Last(), FColor::Red);
		return false;
	}

	TSharedPtr<FJsonObject> RootObject;
	const TSharedRef<TJsonReader<>> Reader = TJsonReaderFactory<>::Create(JsonText);
	if (!FJsonSerializer::Deserialize(Reader, RootObject) || !RootObject.IsValid())
	{
		Warnings.Add(FString::Printf(TEXT("Failed to parse eye motion JSON: %s"), *FilePath));
		ShowDebugMessage(Warnings.Last(), FColor::Red);
		return false;
	}

	Fps = FMath::Max(1.0f, ReadJsonFloat(RootObject, TEXT("fps"), 60.0f));
	DurationSec = FMath::Max(0.0f, ReadJsonFloat(RootObject, TEXT("duration_sec"), 0.0f));

	const TArray<TSharedPtr<FJsonValue>>* FrameValues = nullptr;
	if (!RootObject->TryGetArrayField(TEXT("frames"), FrameValues) || !FrameValues)
	{
		Warnings.Add(TEXT("Eye motion JSON has no frames array."));
		ShowDebugMessage(Warnings.Last(), FColor::Red);
		return false;
	}

	Frames.Reserve(FrameValues->Num());
	for (int32 Index = 0; Index < FrameValues->Num(); ++Index)
	{
		const TSharedPtr<FJsonObject> FrameObject = (*FrameValues)[Index].IsValid() ? (*FrameValues)[Index]->AsObject() : nullptr;
		if (!FrameObject.IsValid())
		{
			continue;
		}

		FTeacherEyeMotionFrame Frame;
		Frame.TimeSec = ReadJsonFloat(FrameObject, TEXT("t"), static_cast<float>(Index) / Fps);
		Frame.LeftEyeYawDeg = ReadJsonFloat(FrameObject, TEXT("LeftEyeYawDeg"), 0.0f);
		Frame.LeftEyePitchDeg = ReadJsonFloat(FrameObject, TEXT("LeftEyePitchDeg"), 0.0f);
		Frame.LeftEyeRollDeg = ReadJsonFloat(FrameObject, TEXT("LeftEyeRollDeg"), 0.0f);
		Frame.RightEyeYawDeg = ReadJsonFloat(FrameObject, TEXT("RightEyeYawDeg"), 0.0f);
		Frame.RightEyePitchDeg = ReadJsonFloat(FrameObject, TEXT("RightEyePitchDeg"), 0.0f);
		Frame.RightEyeRollDeg = ReadJsonFloat(FrameObject, TEXT("RightEyeRollDeg"), 0.0f);
		Frame.HeadYawDeg = ReadJsonFloat(FrameObject, TEXT("HeadYawDeg"), 0.0f);
		Frame.HeadPitchDeg = ReadJsonFloat(FrameObject, TEXT("HeadPitchDeg"), 0.0f);
		Frame.HeadRollDeg = ReadJsonFloat(FrameObject, TEXT("HeadRollDeg"), 0.0f);
		Frames.Add(Frame);
	}

	if (Frames.Num() == 0)
	{
		Warnings.Add(TEXT("Eye motion JSON loaded zero valid frames."));
		ShowDebugMessage(Warnings.Last(), FColor::Red);
		return false;
	}

	if (DurationSec <= 0.0f)
	{
		DurationSec = Frames.Num() / Fps;
	}

	EvaluateAtTime(0.0f);
	ShowDebugMessage(FString::Printf(TEXT("TeacherEyeMotion loaded %d frames from %s"), Frames.Num(), *FilePath), FColor::Green);
	return true;
}

void UTeacherEyeMotionPlayerComponent::StartEyeMotion()
{
	if (Frames.Num() == 0)
	{
		Warnings.Add(TEXT("StartEyeMotion called with no loaded frames."));
		ShowDebugMessage(Warnings.Last(), FColor::Red);
		return;
	}

	PlaybackTimeSec = 0.0f;
	bIsPlaying = true;
	EvaluateAtTime(PlaybackTimeSec);
	DrivePostProcessAnimInstanceVariables();
}

void UTeacherEyeMotionPlayerComponent::StopEyeMotion()
{
	bIsPlaying = false;
}

void UTeacherEyeMotionPlayerComponent::ResetEyeMotion()
{
	PlaybackTimeSec = 0.0f;
	bIsPlaying = false;
	EvaluateAtTime(PlaybackTimeSec);
	DrivePostProcessAnimInstanceVariables();
}

bool UTeacherEyeMotionPlayerComponent::IsEyeMotionPlaying() const
{
	return bIsPlaying;
}

float UTeacherEyeMotionPlayerComponent::GetPlaybackTimeSec() const
{
	return PlaybackTimeSec;
}

float UTeacherEyeMotionPlayerComponent::GetDurationSec() const
{
	return DurationSec;
}

int32 UTeacherEyeMotionPlayerComponent::GetLoadedFrameCount() const
{
	return Frames.Num();
}

float UTeacherEyeMotionPlayerComponent::GetEyeYawDeg() const
{
	return CurrentEyeYawDeg;
}

float UTeacherEyeMotionPlayerComponent::GetEyePitchDeg() const
{
	return CurrentEyePitchDeg;
}

float UTeacherEyeMotionPlayerComponent::GetEyeRollDeg() const
{
	return CurrentEyeRollDeg;
}

TArray<FString> UTeacherEyeMotionPlayerComponent::GetWarnings() const
{
	return Warnings;
}

void UTeacherEyeMotionPlayerComponent::EvaluateAtTime(float TimeSec)
{
	if (Frames.Num() == 0)
	{
		CurrentEyeYawDeg = 0.0f;
		CurrentEyePitchDeg = 0.0f;
		CurrentEyeRollDeg = 0.0f;
		return;
	}

	const float Sample = FMath::Clamp(TimeSec * Fps, 0.0f, static_cast<float>(Frames.Num() - 1));
	const int32 Index0 = FMath::Clamp(FMath::FloorToInt(Sample), 0, Frames.Num() - 1);
	const int32 Index1 = FMath::Clamp(Index0 + 1, 0, Frames.Num() - 1);
	const float Alpha = FMath::Clamp(Sample - static_cast<float>(Index0), 0.0f, 1.0f);
	const FTeacherEyeMotionFrame Frame = InterpolateFrames(Frames[Index0], Frames[Index1], Alpha);

	const float AverageYaw = (Frame.LeftEyeYawDeg + Frame.RightEyeYawDeg) * 0.5f;
	const float AveragePitch = (Frame.LeftEyePitchDeg + Frame.RightEyePitchDeg) * 0.5f;
	const float AverageRoll = (Frame.LeftEyeRollDeg + Frame.RightEyeRollDeg) * 0.5f;

	CurrentEyeYawDeg = AverageYaw * EyeYawMultiplier + EyeYawOffsetDeg;
	CurrentEyePitchDeg = AveragePitch * EyePitchMultiplier + EyePitchOffsetDeg;
	CurrentEyeRollDeg = AverageRoll * EyeRollMultiplier + EyeRollOffsetDeg;
}

FTeacherEyeMotionFrame UTeacherEyeMotionPlayerComponent::InterpolateFrames(const FTeacherEyeMotionFrame& A, const FTeacherEyeMotionFrame& B, float Alpha) const
{
	FTeacherEyeMotionFrame Result;
	Result.TimeSec = FMath::Lerp(A.TimeSec, B.TimeSec, Alpha);
	Result.LeftEyeYawDeg = FMath::Lerp(A.LeftEyeYawDeg, B.LeftEyeYawDeg, Alpha);
	Result.LeftEyePitchDeg = FMath::Lerp(A.LeftEyePitchDeg, B.LeftEyePitchDeg, Alpha);
	Result.LeftEyeRollDeg = FMath::Lerp(A.LeftEyeRollDeg, B.LeftEyeRollDeg, Alpha);
	Result.RightEyeYawDeg = FMath::Lerp(A.RightEyeYawDeg, B.RightEyeYawDeg, Alpha);
	Result.RightEyePitchDeg = FMath::Lerp(A.RightEyePitchDeg, B.RightEyePitchDeg, Alpha);
	Result.RightEyeRollDeg = FMath::Lerp(A.RightEyeRollDeg, B.RightEyeRollDeg, Alpha);
	Result.HeadYawDeg = FMath::Lerp(A.HeadYawDeg, B.HeadYawDeg, Alpha);
	Result.HeadPitchDeg = FMath::Lerp(A.HeadPitchDeg, B.HeadPitchDeg, Alpha);
	Result.HeadRollDeg = FMath::Lerp(A.HeadRollDeg, B.HeadRollDeg, Alpha);
	return Result;
}

void UTeacherEyeMotionPlayerComponent::DrivePostProcessAnimInstanceVariables()
{
	if (!bDrivePostProcessAnimInstanceVariables)
	{
		return;
	}

	if (!CachedFaceComponent.IsValid())
	{
		CachedFaceComponent = FindOwnerFaceComponent();
	}

	USkeletalMeshComponent* FaceComponent = CachedFaceComponent.Get();
	UAnimInstance* AnimInstance = GetTargetAnimInstance(FaceComponent);
	if (!IsValid(AnimInstance))
	{
		ShowDebugMessage(TEXT("TeacherEyeMotion: no valid PostProcess AnimInstance."), FColor::Red);
		return;
	}

	const bool bWroteYaw = SetAnimInstanceFloatVariable(AnimInstance, EyeYawVariableName, CurrentEyeYawDeg);
	const bool bWrotePitch = SetAnimInstanceFloatVariable(AnimInstance, EyePitchVariableName, CurrentEyePitchDeg);
	const bool bWroteRoll = SetAnimInstanceFloatVariable(AnimInstance, EyeRollVariableName, CurrentEyeRollDeg);

	if (bShowDebugMessages)
	{
		const FColor Color = (bWroteYaw || bWrotePitch || bWroteRoll) ? FColor::Green : FColor::Red;
		ShowDebugMessage(
			FString::Printf(TEXT("TeacherEyeMotion: yaw %.2f(%d) pitch %.2f(%d) roll %.2f(%d)"),
				CurrentEyeYawDeg, bWroteYaw ? 1 : 0,
				CurrentEyePitchDeg, bWrotePitch ? 1 : 0,
				CurrentEyeRollDeg, bWroteRoll ? 1 : 0),
			Color);
	}
}

USkeletalMeshComponent* UTeacherEyeMotionPlayerComponent::FindOwnerFaceComponent() const
{
	AActor* Owner = GetOwner();
	if (!IsValid(Owner))
	{
		return nullptr;
	}

	TArray<USkeletalMeshComponent*> MeshComponents;
	Owner->GetComponents<USkeletalMeshComponent>(MeshComponents);

	for (USkeletalMeshComponent* MeshComponent : MeshComponents)
	{
		if (!IsValid(MeshComponent))
		{
			continue;
		}

		const FString ComponentName = MeshComponent->GetName();
		if (ComponentName.Equals(FaceComponentName, ESearchCase::IgnoreCase) ||
			ComponentName.Contains(FaceComponentName, ESearchCase::IgnoreCase))
		{
			return MeshComponent;
		}
	}

	for (USkeletalMeshComponent* MeshComponent : MeshComponents)
	{
		if (!IsValid(MeshComponent))
		{
			continue;
		}

		if (UAnimInstance* AnimInstance = GetTargetAnimInstance(MeshComponent))
		{
			if (FindLooseFloatProperty(AnimInstance, EyeYawVariableName) ||
				FindLooseFloatProperty(AnimInstance, EyePitchVariableName) ||
				FindLooseFloatProperty(AnimInstance, EyeRollVariableName))
			{
				return MeshComponent;
			}
		}
	}

	return nullptr;
}

UAnimInstance* UTeacherEyeMotionPlayerComponent::GetTargetAnimInstance(USkeletalMeshComponent* FaceComponent) const
{
	if (!IsValid(FaceComponent))
	{
		return nullptr;
	}

	if (UAnimInstance* PostProcessInstance = FaceComponent->GetPostProcessInstance())
	{
		return PostProcessInstance;
	}

	return bFallbackToMainAnimInstance ? FaceComponent->GetAnimInstance() : nullptr;
}

bool UTeacherEyeMotionPlayerComponent::SetAnimInstanceFloatVariable(UAnimInstance* AnimInstance, const FName& VariableName, float Value) const
{
	if (!IsValid(AnimInstance) || VariableName.IsNone())
	{
		return false;
	}

	FNumericProperty* FloatProperty = FindLooseFloatProperty(AnimInstance, VariableName);
	if (!FloatProperty)
	{
		return false;
	}

	FloatProperty->SetFloatingPointPropertyValue(
		FloatProperty->ContainerPtrToValuePtr<void>(AnimInstance),
		static_cast<double>(Value));
	return true;
}

FNumericProperty* UTeacherEyeMotionPlayerComponent::FindLooseFloatProperty(UAnimInstance* AnimInstance, const FName& VariableName) const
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

	const FString TargetName = NormalizeVariableName(VariableName.ToString());
	for (TFieldIterator<FProperty> It(AnimInstance->GetClass()); It; ++It)
	{
		FNumericProperty* FloatProperty = CastField<FNumericProperty>(*It);
		if (!FloatProperty || !FloatProperty->IsFloatingPoint())
		{
			continue;
		}

		const FString PropertyName = NormalizeVariableName(FloatProperty->GetName());
		const FString DisplayName = NormalizeVariableName(FloatProperty->GetDisplayNameText().ToString());
		if (PropertyName == TargetName || DisplayName == TargetName ||
			PropertyName.EndsWith(TargetName) || DisplayName.EndsWith(TargetName))
		{
			return FloatProperty;
		}
	}

	return nullptr;
}

FString UTeacherEyeMotionPlayerComponent::NormalizeVariableName(const FString& Name)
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

float UTeacherEyeMotionPlayerComponent::ReadJsonFloat(const TSharedPtr<FJsonObject>& Object, const TCHAR* FieldName, float DefaultValue)
{
	if (!Object.IsValid())
	{
		return DefaultValue;
	}

	double Value = 0.0;
	if (Object->TryGetNumberField(FieldName, Value))
	{
		return static_cast<float>(Value);
	}

	return DefaultValue;
}

void UTeacherEyeMotionPlayerComponent::ShowDebugMessage(const FString& Message, const FColor& Color)
{
	if (!bShowDebugMessages || !GEngine)
	{
		return;
	}

	UWorld* World = GetWorld();
	const float Now = World ? World->GetTimeSeconds() : PlaybackTimeSec;
	if (Now - LastDebugMessageTime < 0.2f)
	{
		return;
	}

	LastDebugMessageTime = Now;
	GEngine->AddOnScreenDebugMessage(
		reinterpret_cast<uint64>(this),
		0.35f,
		Color,
		Message);
}
