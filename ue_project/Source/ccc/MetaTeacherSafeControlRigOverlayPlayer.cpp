#include "MetaTeacherSafeControlRigOverlayPlayer.h"

#include "ControlRigComponent.h"
#include "Dom/JsonObject.h"
#include "Engine/Engine.h"
#include "Kismet/GameplayStatics.h"
#include "Misc/FileHelper.h"
#include "Serialization/JsonReader.h"
#include "Serialization/JsonSerializer.h"

namespace
{
	bool ReadFloatArray3(const TSharedPtr<FJsonObject>& Obj, const TCHAR* FieldName, FVector& OutVector)
	{
		if (!Obj.IsValid())
		{
			return false;
		}

		const TArray<TSharedPtr<FJsonValue>>* ArrayValue = nullptr;
		if (!Obj->TryGetArrayField(FieldName, ArrayValue) || !ArrayValue || ArrayValue->Num() < 3)
		{
			return false;
		}

		double X = 0.0;
		double Y = 0.0;
		double Z = 0.0;

		(*ArrayValue)[0]->TryGetNumber(X);
		(*ArrayValue)[1]->TryGetNumber(Y);
		(*ArrayValue)[2]->TryGetNumber(Z);

		OutVector = FVector(static_cast<float>(X), static_cast<float>(Y), static_cast<float>(Z));
		return true;
	}

	bool ReadRotatorArray3(const TSharedPtr<FJsonObject>& Obj, const TCHAR* FieldName, FRotator& OutRotator)
	{
		FVector Temp;
		if (!ReadFloatArray3(Obj, FieldName, Temp))
		{
			return false;
		}

		// JSON 中 rotation_offset 使用 [Pitch, Yaw, Roll]，单位是度。
		OutRotator = FRotator(Temp.X, Temp.Y, Temp.Z);
		return true;
	}

	void ParseOneControlObject(
		const FString& ControlNameText,
		const TSharedPtr<FJsonObject>& ControlObject,
		FMetaTeacherSafeControlOffset& OutOffset
	)
	{
		OutOffset.ControlName = FName(*ControlNameText);
		OutOffset.LocationOffset = FVector::ZeroVector;
		OutOffset.RotationOffset = FRotator::ZeroRotator;
		OutOffset.Weight = 1.0f;

		FVector LocationOffset;
		if (ReadFloatArray3(ControlObject, TEXT("location_offset"), LocationOffset)
			|| ReadFloatArray3(ControlObject, TEXT("offset"), LocationOffset)
			|| ReadFloatArray3(ControlObject, TEXT("location"), LocationOffset))
		{
			OutOffset.LocationOffset = LocationOffset;
		}

		FRotator RotationOffset;
		if (ReadRotatorArray3(ControlObject, TEXT("rotation_offset"), RotationOffset)
			|| ReadRotatorArray3(ControlObject, TEXT("rotation"), RotationOffset))
		{
			OutOffset.RotationOffset = RotationOffset;
		}

		double Weight = 1.0;
		if (ControlObject->TryGetNumberField(TEXT("weight"), Weight))
		{
			OutOffset.Weight = static_cast<float>(Weight);
		}
	}
}

AMetaTeacherSafeControlRigOverlayPlayer::AMetaTeacherSafeControlRigOverlayPlayer()
{
	PrimaryActorTick.bCanEverTick = true;
	PrimaryActorTick.TickGroup = TG_PostUpdateWork;
}

void AMetaTeacherSafeControlRigOverlayPlayer::BeginPlay()
{
	Super::BeginPlay();

	if (bAutoLoadAndPlayOnBeginPlay)
	{
		ReloadAndPlay();
	}
}

void AMetaTeacherSafeControlRigOverlayPlayer::Tick(float DeltaSeconds)
{
	Super::Tick(DeltaSeconds);

	if (!bPlaying || Frames.Num() == 0 || DurationSec <= 0.0f)
	{
		return;
	}

	PlaybackTimeSec += DeltaSeconds;

	if (PlaybackTimeSec >= DurationSec)
	{
		if (bLoop)
		{
			PlaybackTimeSec = FMath::Fmod(PlaybackTimeSec, DurationSec);
		}
		else
		{
			ApplyAtTime(DurationSec);
			StopAndRestore();
			return;
		}
	}

	ApplyAtTime(PlaybackTimeSec);
}

void AMetaTeacherSafeControlRigOverlayPlayer::EndPlay(const EEndPlayReason::Type EndPlayReason)
{
	RestoreBasePose();
	Super::EndPlay(EndPlayReason);
}

bool AMetaTeacherSafeControlRigOverlayPlayer::LoadPlanFromFile(const FString& FilePath)
{
	Frames.Reset();
	RequiredControlNames.Reset();
	PlaybackTimeSec = 0.0f;
	DurationSec = 0.0f;
	FPS = 60.0f;

	FString JsonText;
	if (!FFileHelper::LoadFileToString(JsonText, *FilePath))
	{
		ShowDebugMessage(FString::Printf(TEXT("Safe overlay JSON read failed: %s"), *FilePath), FColor::Red);
		return false;
	}

	TSharedPtr<FJsonObject> RootObject;
	const TSharedRef<TJsonReader<>> Reader = TJsonReaderFactory<>::Create(JsonText);
	if (!FJsonSerializer::Deserialize(Reader, RootObject) || !RootObject.IsValid())
	{
		ShowDebugMessage(FString::Printf(TEXT("Safe overlay JSON parse failed: %s"), *FilePath), FColor::Red);
		return false;
	}

	double NumberValue = 60.0;
	if (RootObject->TryGetNumberField(TEXT("fps"), NumberValue))
	{
		FPS = FMath::Max(1.0f, static_cast<float>(NumberValue));
	}

	const TArray<TSharedPtr<FJsonValue>>* FrameValues = nullptr;
	if (!RootObject->TryGetArrayField(TEXT("frames"), FrameValues) || !FrameValues)
	{
		ShowDebugMessage(TEXT("Safe overlay JSON has no frames array."), FColor::Red);
		return false;
	}

	int32 FrameCounter = 0;
	for (const TSharedPtr<FJsonValue>& FrameValue : *FrameValues)
	{
		const TSharedPtr<FJsonObject> FrameObject = FrameValue.IsValid() ? FrameValue->AsObject() : nullptr;
		if (!FrameObject.IsValid())
		{
			continue;
		}

		FMetaTeacherSafeOverlayFrame Frame;
		Frame.TimeSec = static_cast<float>(FrameCounter) / FPS;

		double TimeValue = 0.0;
		if (FrameObject->TryGetNumberField(TEXT("time"), TimeValue))
		{
			Frame.TimeSec = static_cast<float>(TimeValue);
		}
		else if (FrameObject->TryGetNumberField(TEXT("time_sec"), TimeValue))
		{
			Frame.TimeSec = static_cast<float>(TimeValue);
		}

		TSharedPtr<FJsonObject> ControlsObject = FrameObject;

		const TSharedPtr<FJsonValue>* ControlsValue = FrameObject->Values.Find(TEXT("controls"));
		if (ControlsValue && ControlsValue->IsValid() && (*ControlsValue)->Type == EJson::Object)
		{
			ControlsObject = (*ControlsValue)->AsObject();
		}

		if (!ControlsObject.IsValid())
		{
			continue;
		}

		for (const TPair<FString, TSharedPtr<FJsonValue>>& Pair : ControlsObject->Values)
		{
			const FString& ControlNameText = Pair.Key;

			if (!ControlNameText.StartsWith(TEXT("CTRL_")))
			{
				continue;
			}

			const TSharedPtr<FJsonObject> ControlObject = Pair.Value.IsValid() ? Pair.Value->AsObject() : nullptr;
			if (!ControlObject.IsValid())
			{
				continue;
			}

			FMetaTeacherSafeControlOffset Offset;
			ParseOneControlObject(ControlNameText, ControlObject, Offset);

			if (bBlockMouthAndJawControls && IsBlockedControlName(Offset.ControlName))
			{
				continue;
			}

			Frame.Offsets.Add(Offset);
			RequiredControlNames.Add(Offset.ControlName);
		}

		Frames.Add(Frame);
		FrameCounter++;
	}

	Frames.Sort([](const FMetaTeacherSafeOverlayFrame& A, const FMetaTeacherSafeOverlayFrame& B)
	{
		return A.TimeSec < B.TimeSec;
	});

	NumberValue = 0.0;
	if (RootObject->TryGetNumberField(TEXT("duration"), NumberValue) || RootObject->TryGetNumberField(TEXT("duration_sec"), NumberValue))
	{
		DurationSec = FMath::Max(0.0f, static_cast<float>(NumberValue));
	}
	else if (Frames.Num() > 0)
	{
		DurationSec = Frames.Last().TimeSec;
		if (DurationSec <= 0.0f)
		{
			DurationSec = static_cast<float>(Frames.Num()) / FPS;
		}
	}

	JsonPath = FilePath;

	ShowDebugMessage(
		FString::Printf(
			TEXT("Loaded safe overlay JSON: frames=%d controls=%d fps=%.1f duration=%.2fs"),
			Frames.Num(),
			RequiredControlNames.Num(),
			FPS,
			DurationSec
		),
		FColor::Green
	);

	return Frames.Num() > 0 && RequiredControlNames.Num() > 0;
}

bool AMetaTeacherSafeControlRigOverlayPlayer::ReloadAndPlay()
{
	if (!LoadPlanFromFile(JsonPath))
	{
		return false;
	}

	return StartPlayback();
}

bool AMetaTeacherSafeControlRigOverlayPlayer::StartPlayback()
{
	if (!RecacheBasePose())
	{
		return false;
	}

	PlaybackTimeSec = 0.0f;
	bPlaying = true;
	ApplyAtTime(0.0f);

	ShowDebugMessage(TEXT("Safe overlay playback started."), FColor::Green);
	return true;
}

void AMetaTeacherSafeControlRigOverlayPlayer::StopAndRestore()
{
	bPlaying = false;

	if (bRestoreBaseWhenStop)
	{
		RestoreBasePose();
	}

	ShowDebugMessage(TEXT("Safe overlay stopped and restored."), FColor::Yellow);
}

void AMetaTeacherSafeControlRigOverlayPlayer::RestoreBasePose()
{
	UControlRigComponent* ControlRigComponent = ResolveControlRigComponent();
	if (!ControlRigComponent || BaseTransforms.Num() == 0)
	{
		return;
	}

	for (const TPair<FName, FTransform>& Pair : BaseTransforms)
	{
		ControlRigComponent->SetControlTransform(
			Pair.Key,
			Pair.Value,
			EControlRigComponentSpace::WorldSpace
		);
	}

	ControlRigComponent->Update(0.0f);
}

bool AMetaTeacherSafeControlRigOverlayPlayer::RecacheBasePose()
{
	UControlRigComponent* ControlRigComponent = ResolveControlRigComponent();
	if (!ControlRigComponent)
	{
		ShowDebugMessage(TEXT("FaceRuntimeControlRig not found."), FColor::Red);
		return false;
	}

	BaseTransforms.Reset();

	for (const FName& ControlName : RequiredControlNames)
	{
		if (ControlName.IsNone())
		{
			continue;
		}

		const FTransform BaseTransform =
			ControlRigComponent->GetControlTransform(
				ControlName,
				EControlRigComponentSpace::WorldSpace
			);

		BaseTransforms.Add(ControlName, BaseTransform);
	}

	bBaseCached = BaseTransforms.Num() > 0;

	ShowDebugMessage(
		FString::Printf(TEXT("Cached safe base pose controls=%d"), BaseTransforms.Num()),
		bBaseCached ? FColor::Green : FColor::Red
	);

	return bBaseCached;
}

bool AMetaTeacherSafeControlRigOverlayPlayer::ApplyAtTime(float TimeSec)
{
	UControlRigComponent* ControlRigComponent = ResolveControlRigComponent();
	if (!ControlRigComponent || !bBaseCached || Frames.Num() == 0)
	{
		return false;
	}

	int32 IndexA = 0;
	int32 IndexB = 0;
	float Alpha = 0.0f;

	if (!FindFramePair(TimeSec, IndexA, IndexB, Alpha))
	{
		return false;
	}

	const FMetaTeacherSafeOverlayFrame& FrameA = Frames[IndexA];
	const FMetaTeacherSafeOverlayFrame& FrameB = Frames[IndexB];

	for (const FName& ControlName : RequiredControlNames)
	{
		const FTransform* BaseTransform = BaseTransforms.Find(ControlName);
		if (!BaseTransform)
		{
			continue;
		}

		FMetaTeacherSafeControlOffset OffsetA;
		FMetaTeacherSafeControlOffset OffsetB;

		const bool bHasA = FindOffsetInFrame(FrameA, ControlName, OffsetA);
		const bool bHasB = FindOffsetInFrame(FrameB, ControlName, OffsetB);

		if (!bHasA && !bHasB)
		{
			continue;
		}

		if (!bHasA)
		{
			OffsetA.ControlName = ControlName;
			OffsetA.LocationOffset = FVector::ZeroVector;
			OffsetA.RotationOffset = FRotator::ZeroRotator;
			OffsetA.Weight = 1.0f;
		}

		if (!bHasB)
		{
			OffsetB.ControlName = ControlName;
			OffsetB.LocationOffset = FVector::ZeroVector;
			OffsetB.RotationOffset = FRotator::ZeroRotator;
			OffsetB.Weight = 1.0f;
		}

		const FVector LocationOffset =
			FMath::Lerp(OffsetA.LocationOffset * OffsetA.Weight, OffsetB.LocationOffset * OffsetB.Weight, Alpha)
			* GlobalLocationScale;

		const FRotator RotationOffset(
			FMath::Lerp(OffsetA.RotationOffset.Pitch * OffsetA.Weight, OffsetB.RotationOffset.Pitch * OffsetB.Weight, Alpha) * GlobalRotationScale,
			FMath::Lerp(OffsetA.RotationOffset.Yaw * OffsetA.Weight, OffsetB.RotationOffset.Yaw * OffsetB.Weight, Alpha) * GlobalRotationScale,
			FMath::Lerp(OffsetA.RotationOffset.Roll * OffsetA.Weight, OffsetB.RotationOffset.Roll * OffsetB.Weight, Alpha) * GlobalRotationScale
		);

		FTransform NewTransform = *BaseTransform;
		NewTransform.SetLocation(BaseTransform->GetLocation() + LocationOffset);
		NewTransform.SetRotation((BaseTransform->GetRotation().Rotator() + RotationOffset).Quaternion());

		ControlRigComponent->SetControlTransform(
			ControlName,
			NewTransform,
			EControlRigComponentSpace::WorldSpace
		);
	}

	ControlRigComponent->Update(0.0f);
	return true;
}

bool AMetaTeacherSafeControlRigOverlayPlayer::IsPlaying() const
{
	return bPlaying;
}

int32 AMetaTeacherSafeControlRigOverlayPlayer::GetLoadedFrameCount() const
{
	return Frames.Num();
}

float AMetaTeacherSafeControlRigOverlayPlayer::GetDurationSec() const
{
	return DurationSec;
}

bool AMetaTeacherSafeControlRigOverlayPlayer::IsBlockedControlName(const FName& ControlName) const
{
	const FString Lower = ControlName.ToString().ToLower();

	return Lower.Contains(TEXT("jaw"))
		|| Lower.Contains(TEXT("mouth"))
		|| Lower.Contains(TEXT("lip"))
		|| Lower.Contains(TEXT("teeth"))
		|| Lower.Contains(TEXT("tongue"));
}

bool AMetaTeacherSafeControlRigOverlayPlayer::FindOffsetInFrame(
	const FMetaTeacherSafeOverlayFrame& Frame,
	const FName& ControlName,
	FMetaTeacherSafeControlOffset& OutOffset
) const
{
	for (const FMetaTeacherSafeControlOffset& Offset : Frame.Offsets)
	{
		if (Offset.ControlName == ControlName)
		{
			OutOffset = Offset;
			return true;
		}
	}

	return false;
}

bool AMetaTeacherSafeControlRigOverlayPlayer::FindFramePair(float TimeSec, int32& OutA, int32& OutB, float& OutAlpha) const
{
	if (Frames.Num() == 0)
	{
		return false;
	}

	if (Frames.Num() == 1 || TimeSec <= Frames[0].TimeSec)
	{
		OutA = 0;
		OutB = 0;
		OutAlpha = 0.0f;
		return true;
	}

	if (TimeSec >= Frames.Last().TimeSec)
	{
		OutA = Frames.Num() - 1;
		OutB = Frames.Num() - 1;
		OutAlpha = 0.0f;
		return true;
	}

	for (int32 i = 0; i < Frames.Num() - 1; ++i)
	{
		const float T0 = Frames[i].TimeSec;
		const float T1 = Frames[i + 1].TimeSec;

		if (TimeSec >= T0 && TimeSec <= T1)
		{
			OutA = i;
			OutB = i + 1;

			const float Denom = FMath::Max(0.0001f, T1 - T0);
			OutAlpha = FMath::Clamp((TimeSec - T0) / Denom, 0.0f, 1.0f);
			return true;
		}
	}

	OutA = Frames.Num() - 1;
	OutB = Frames.Num() - 1;
	OutAlpha = 0.0f;
	return true;
}

UControlRigComponent* AMetaTeacherSafeControlRigOverlayPlayer::ResolveControlRigComponent()
{
	if (CachedControlRigComponent.IsValid())
	{
		return CachedControlRigComponent.Get();
	}

	UWorld* World = GetWorld();
	if (!World)
	{
		return nullptr;
	}

	TArray<AActor*> Actors;
	UGameplayStatics::GetAllActorsOfClass(World, AActor::StaticClass(), Actors);

	for (AActor* Actor : Actors)
	{
		if (!IsValid(Actor))
		{
			continue;
		}

		FString ActorText = Actor->GetName();

#if WITH_EDITOR
		ActorText += TEXT(" ");
		ActorText += Actor->GetActorLabel();
#endif

		if (!TargetActorNameContains.IsEmpty() && !ActorText.Contains(TargetActorNameContains))
		{
			continue;
		}

		TArray<UControlRigComponent*> Components;
		Actor->GetComponents<UControlRigComponent>(Components);

		for (UControlRigComponent* Component : Components)
		{
			if (!IsValid(Component))
			{
				continue;
			}

			const FString ComponentName = Component->GetName();

			if (
				ControlRigComponentName.IsNone()
				|| Component->GetFName() == ControlRigComponentName
				|| ComponentName.Contains(ControlRigComponentName.ToString())
			)
			{
				CachedControlRigComponent = Component;

				ShowDebugMessage(
					FString::Printf(TEXT("Resolved safe ControlRig: %s.%s"), *ActorText, *ComponentName),
					FColor::Green
				);

				return Component;
			}
		}
	}

	return nullptr;
}

void AMetaTeacherSafeControlRigOverlayPlayer::ShowDebugMessage(const FString& Message, const FColor& Color) const
{
	UE_LOG(LogTemp, Log, TEXT("[MetaTeacherSafeOverlay] %s"), *Message);

	if (bShowDebugMessages && GEngine)
	{
		GEngine->AddOnScreenDebugMessage(
			-1,
			2.5f,
			Color,
			FString::Printf(TEXT("SafeOverlay: %s"), *Message)
		);
	}
}
