#include "MetaTeacherSafeControlRigValueOverlayPlayer.h"

#include "ControlRigComponent.h"
#include "Dom/JsonObject.h"
#include "Engine/Engine.h"
#include "Kismet/GameplayStatics.h"
#include "Misc/FileHelper.h"
#include "Serialization/JsonReader.h"
#include "Serialization/JsonSerializer.h"

namespace
{
	bool ReadVector2DArray(const TSharedPtr<FJsonObject>& Obj, const TCHAR* FieldName, FVector2D& OutVector)
	{
		if (!Obj.IsValid())
		{
			return false;
		}

		const TArray<TSharedPtr<FJsonValue>>* ArrayValue = nullptr;
		if (!Obj->TryGetArrayField(FieldName, ArrayValue) || !ArrayValue || ArrayValue->Num() < 2)
		{
			return false;
		}

		double X = 0.0;
		double Y = 0.0;
		(*ArrayValue)[0]->TryGetNumber(X);
		(*ArrayValue)[1]->TryGetNumber(Y);
		OutVector = FVector2D(static_cast<float>(X), static_cast<float>(Y));
		return true;
	}

	void ParseOneControlObject(
		const FString& ControlNameText,
		const TSharedPtr<FJsonObject>& ControlObject,
		FMetaTeacherSafeValueControl& OutControl
	)
	{
		OutControl.ControlName = FName(*ControlNameText);
		OutControl.ValueType = EMetaTeacherSafeValueType::Vector2D;
		OutControl.FloatValue = 0.0f;
		OutControl.Vector2DValue = FVector2D::ZeroVector;

		FString TypeText;
		if (ControlObject->TryGetStringField(TEXT("type"), TypeText))
		{
			if (TypeText.Equals(TEXT("float"), ESearchCase::IgnoreCase))
			{
				OutControl.ValueType = EMetaTeacherSafeValueType::Float;
			}
			else
			{
				OutControl.ValueType = EMetaTeacherSafeValueType::Vector2D;
			}
		}

		FVector2D Vec;
		if (ReadVector2DArray(ControlObject, TEXT("value2d"), Vec)
			|| ReadVector2DArray(ControlObject, TEXT("vector2d"), Vec)
			|| ReadVector2DArray(ControlObject, TEXT("value"), Vec))
		{
			OutControl.ValueType = EMetaTeacherSafeValueType::Vector2D;
			OutControl.Vector2DValue = Vec;
			return;
		}

		double NumberValue = 0.0;
		if (ControlObject->TryGetNumberField(TEXT("value"), NumberValue)
			|| ControlObject->TryGetNumberField(TEXT("float"), NumberValue)
			|| ControlObject->TryGetNumberField(TEXT("float_value"), NumberValue))
		{
			OutControl.ValueType = EMetaTeacherSafeValueType::Float;
			OutControl.FloatValue = static_cast<float>(NumberValue);
		}
	}
}

AMetaTeacherSafeControlRigValueOverlayPlayer::AMetaTeacherSafeControlRigValueOverlayPlayer()
{
	PrimaryActorTick.bCanEverTick = true;
	PrimaryActorTick.TickGroup = TG_PrePhysics;
}

void AMetaTeacherSafeControlRigValueOverlayPlayer::BeginPlay()
{
	Super::BeginPlay();

	if (bAutoLoadAndPlayOnBeginPlay)
	{
		ReloadAndPlay();
	}
}

void AMetaTeacherSafeControlRigValueOverlayPlayer::Tick(float DeltaSeconds)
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
			LastFramePairIndex = 0;
		}
		else
		{
			ApplyAtTime(DurationSec);
			StopAndReset();
			return;
		}
	}

	ApplyAtTime(PlaybackTimeSec);
}

void AMetaTeacherSafeControlRigValueOverlayPlayer::EndPlay(const EEndPlayReason::Type EndPlayReason)
{
	if (bResetToZeroWhenStop)
	{
		ResetControlsToZero();
	}

	Super::EndPlay(EndPlayReason);
}

bool AMetaTeacherSafeControlRigValueOverlayPlayer::LoadPlanFromFile(const FString& FilePath)
{
	Frames.Reset();
	RequiredControlNames.Reset();
	ControlTypes.Reset();
	OrderedControlNames.Reset();
	OrderedControlTypes.Reset();
	PlaybackTimeSec = 0.0f;
	DurationSec = 0.0f;
	FPS = 60.0f;
	LastFramePairIndex = 0;

	FString JsonText;
	if (!FFileHelper::LoadFileToString(JsonText, *FilePath))
	{
		ShowDebugMessage(FString::Printf(TEXT("Safe value overlay JSON read failed: %s"), *FilePath), FColor::Red);
		return false;
	}

	TSharedPtr<FJsonObject> RootObject;
	const TSharedRef<TJsonReader<>> Reader = TJsonReaderFactory<>::Create(JsonText);
	if (!FJsonSerializer::Deserialize(Reader, RootObject) || !RootObject.IsValid())
	{
		ShowDebugMessage(FString::Printf(TEXT("Safe value overlay JSON parse failed: %s"), *FilePath), FColor::Red);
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
		ShowDebugMessage(TEXT("Safe value overlay JSON has no frames array."), FColor::Red);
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

		FMetaTeacherSafeValueFrame Frame;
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

			FMetaTeacherSafeValueControl Control;
			ParseOneControlObject(ControlNameText, ControlObject, Control);

			if (bBlockMouthAndJawControls && IsBlockedControlName(Control.ControlName))
			{
				continue;
			}

			Frame.Controls.Add(Control);
			RequiredControlNames.Add(Control.ControlName);
			ControlTypes.Add(Control.ControlName, Control.ValueType);
		}

		Frames.Add(Frame);
		FrameCounter++;
	}

	Frames.Sort([](const FMetaTeacherSafeValueFrame& A, const FMetaTeacherSafeValueFrame& B)
	{
		return A.TimeSec < B.TimeSec;
	});
	BuildIndexedControlCache();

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
			TEXT("Loaded safe VALUE overlay JSON: frames=%d controls=%d fps=%.1f duration=%.2fs"),
			Frames.Num(),
			OrderedControlNames.Num(),
			FPS,
			DurationSec
		),
		FColor::Green
	);

	return Frames.Num() > 0 && OrderedControlNames.Num() > 0;
}

bool AMetaTeacherSafeControlRigValueOverlayPlayer::ReloadAndPlay()
{
	if (!LoadPlanFromFile(JsonPath))
	{
		return false;
	}

	return StartPlayback();
}

bool AMetaTeacherSafeControlRigValueOverlayPlayer::StartPlayback()
{
	PlaybackTimeSec = 0.0f;
	LastFramePairIndex = 0;
	bPlaying = true;
	ApplyAtTime(0.0f);

	ShowDebugMessage(TEXT("Safe VALUE overlay playback started."), FColor::Green);
	return true;
}

void AMetaTeacherSafeControlRigValueOverlayPlayer::StopAndReset()
{
	bPlaying = false;

	if (bResetToZeroWhenStop)
	{
		ResetControlsToZero();
	}

	ShowDebugMessage(TEXT("Safe VALUE overlay stopped and reset."), FColor::Yellow);
}

void AMetaTeacherSafeControlRigValueOverlayPlayer::ResetControlsToZero()
{
	UControlRigComponent* ControlRigComponent = ResolveControlRigComponent();
	if (!ControlRigComponent)
	{
		return;
	}

	for (int32 ControlIndex = 0; ControlIndex < OrderedControlNames.Num(); ++ControlIndex)
	{
		const FName ControlName = OrderedControlNames[ControlIndex];
		const EMetaTeacherSafeValueType Type = OrderedControlTypes[ControlIndex];

		if (Type == EMetaTeacherSafeValueType::Vector2D)
		{
			ControlRigComponent->SetControlVector2D(ControlName, FVector2D::ZeroVector);
		}
		else
		{
			ControlRigComponent->SetControlFloat(ControlName, 0.0f);
		}
	}

}

bool AMetaTeacherSafeControlRigValueOverlayPlayer::ApplyAtTime(float TimeSec)
{
	UControlRigComponent* ControlRigComponent = ResolveControlRigComponent();
	if (!ControlRigComponent || Frames.Num() == 0)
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

	const FMetaTeacherSafeValueFrame& FrameA = Frames[IndexA];
	const FMetaTeacherSafeValueFrame& FrameB = Frames[IndexB];
	const int32 ControlCount = OrderedControlNames.Num();

	if (
		OrderedControlTypes.Num() != ControlCount
		|| FrameA.Controls.Num() != ControlCount
		|| FrameB.Controls.Num() != ControlCount
	)
	{
		return false;
	}

	for (int32 ControlIndex = 0; ControlIndex < ControlCount; ++ControlIndex)
	{
		const FName ControlName = OrderedControlNames[ControlIndex];
		const EMetaTeacherSafeValueType Type = OrderedControlTypes[ControlIndex];
		const FMetaTeacherSafeValueControl& ControlA = FrameA.Controls[ControlIndex];
		const FMetaTeacherSafeValueControl& ControlB = FrameB.Controls[ControlIndex];

		if (Type == EMetaTeacherSafeValueType::Vector2D)
		{
			const FVector2D Value =
				FMath::Lerp(ControlA.Vector2DValue, ControlB.Vector2DValue, Alpha)
				* GlobalValueScale;

			ControlRigComponent->SetControlVector2D(ControlName, Value);
		}
		else
		{
			const float Value =
				FMath::Lerp(ControlA.FloatValue, ControlB.FloatValue, Alpha)
				* GlobalValueScale;

			ControlRigComponent->SetControlFloat(ControlName, Value);
		}
	}

	return true;
}

bool AMetaTeacherSafeControlRigValueOverlayPlayer::IsPlaying() const
{
	return bPlaying;
}

int32 AMetaTeacherSafeControlRigValueOverlayPlayer::GetLoadedFrameCount() const
{
	return Frames.Num();
}

float AMetaTeacherSafeControlRigValueOverlayPlayer::GetDurationSec() const
{
	return DurationSec;
}

bool AMetaTeacherSafeControlRigValueOverlayPlayer::IsBlockedControlName(const FName& ControlName) const
{
	const FString Lower = ControlName.ToString().ToLower();

	return Lower.Contains(TEXT("jaw"))
		|| Lower.Contains(TEXT("mouth"))
		|| Lower.Contains(TEXT("lip"))
		|| Lower.Contains(TEXT("teeth"))
		|| Lower.Contains(TEXT("tongue"));
}

void AMetaTeacherSafeControlRigValueOverlayPlayer::BuildIndexedControlCache()
{
	OrderedControlNames.Reset(RequiredControlNames.Num());
	OrderedControlTypes.Reset(RequiredControlNames.Num());

	for (const FName& ControlName : RequiredControlNames)
	{
		OrderedControlNames.Add(ControlName);
	}

	OrderedControlNames.Sort([](const FName& A, const FName& B)
	{
		return A.LexicalLess(B);
	});

	for (const FName& ControlName : OrderedControlNames)
	{
		const EMetaTeacherSafeValueType* Type = ControlTypes.Find(ControlName);
		OrderedControlTypes.Add(
			Type ? *Type : EMetaTeacherSafeValueType::Vector2D
		);
	}

	for (FMetaTeacherSafeValueFrame& Frame : Frames)
	{
		TMap<FName, FMetaTeacherSafeValueControl> ControlsByName;
		ControlsByName.Reserve(Frame.Controls.Num());

		for (FMetaTeacherSafeValueControl& Control : Frame.Controls)
		{
			ControlsByName.Add(Control.ControlName, MoveTemp(Control));
		}

		Frame.Controls.Reset(OrderedControlNames.Num());
		for (int32 ControlIndex = 0; ControlIndex < OrderedControlNames.Num(); ++ControlIndex)
		{
			const FName ControlName = OrderedControlNames[ControlIndex];
			if (FMetaTeacherSafeValueControl* Existing = ControlsByName.Find(ControlName))
			{
				Frame.Controls.Add(MoveTemp(*Existing));
				continue;
			}

			FMetaTeacherSafeValueControl ZeroControl;
			ZeroControl.ControlName = ControlName;
			ZeroControl.ValueType = OrderedControlTypes[ControlIndex];
			ZeroControl.FloatValue = 0.0f;
			ZeroControl.Vector2DValue = FVector2D::ZeroVector;
			Frame.Controls.Add(MoveTemp(ZeroControl));
		}
	}
}

bool AMetaTeacherSafeControlRigValueOverlayPlayer::FindFramePair(float TimeSec, int32& OutA, int32& OutB, float& OutAlpha)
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

	int32 FrameIndex = FMath::Clamp(LastFramePairIndex, 0, Frames.Num() - 2);

	while (FrameIndex > 0 && TimeSec < Frames[FrameIndex].TimeSec)
	{
		--FrameIndex;
	}

	while (FrameIndex < Frames.Num() - 2 && TimeSec > Frames[FrameIndex + 1].TimeSec)
	{
		++FrameIndex;
	}

	LastFramePairIndex = FrameIndex;
	OutA = FrameIndex;
	OutB = FrameIndex + 1;

	const float T0 = Frames[OutA].TimeSec;
	const float T1 = Frames[OutB].TimeSec;
	const float Denom = FMath::Max(0.0001f, T1 - T0);
	OutAlpha = FMath::Clamp((TimeSec - T0) / Denom, 0.0f, 1.0f);
	return true;
}

UControlRigComponent* AMetaTeacherSafeControlRigValueOverlayPlayer::ResolveControlRigComponent()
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
				Component->AddTickPrerequisiteActor(this);

				ShowDebugMessage(
					FString::Printf(TEXT("Resolved safe VALUE ControlRig: %s.%s"), *ActorText, *ComponentName),
					FColor::Green
				);

				return Component;
			}
		}
	}

	return nullptr;
}

void AMetaTeacherSafeControlRigValueOverlayPlayer::ShowDebugMessage(const FString& Message, const FColor& Color) const
{
	UE_LOG(LogTemp, Log, TEXT("[MetaTeacherSafeValueOverlay] %s"), *Message);

	if (bShowDebugMessages && GEngine)
	{
		GEngine->AddOnScreenDebugMessage(
			-1,
			2.5f,
			Color,
			FString::Printf(TEXT("SafeValue: %s"), *Message)
		);
	}
}
