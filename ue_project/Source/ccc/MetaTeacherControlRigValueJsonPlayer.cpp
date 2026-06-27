#include "MetaTeacherControlRigValueJsonPlayer.h"

#include "ControlRigComponent.h"
#include "Dom/JsonObject.h"
#include "Engine/Engine.h"
#include "Engine/World.h"
#include "Kismet/GameplayStatics.h"
#include "Misc/FileHelper.h"
#include "Serialization/JsonReader.h"
#include "Serialization/JsonSerializer.h"

AMetaTeacherControlRigValueJsonPlayer::AMetaTeacherControlRigValueJsonPlayer()
{
	PrimaryActorTick.bCanEverTick = true;
	PrimaryActorTick.TickGroup = TG_PostUpdateWork;
}

void AMetaTeacherControlRigValueJsonPlayer::BeginPlay()
{
	Super::BeginPlay();

	if (bAutoLoadAndPlayOnBeginPlay)
	{
		ReloadAndPlay();
	}
}

void AMetaTeacherControlRigValueJsonPlayer::Tick(float DeltaSeconds)
{
	Super::Tick(DeltaSeconds);

	if (!bPlaying || Frames.Num() == 0 || Specs.Num() == 0 || FPS <= 0.0f)
	{
		return;
	}

	PlaybackTimeSec += DeltaSeconds;
	if (DurationSec > 0.0f && PlaybackTimeSec >= DurationSec)
	{
		if (bLoop)
		{
			PlaybackTimeSec = FMath::Fmod(PlaybackTimeSec, DurationSec);
			LastAppliedFrame = INDEX_NONE;
		}
		else
		{
			ApplyFrameIndex(Frames.Num() - 1);
			StopPlayback();
			return;
		}
	}

	const int32 FrameIndex = FMath::Clamp(FMath::FloorToInt(PlaybackTimeSec * FPS), 0, Frames.Num() - 1);
	if (FrameIndex != LastAppliedFrame)
	{
		ApplyFrameIndex(FrameIndex);
	}
}

bool AMetaTeacherControlRigValueJsonPlayer::LoadJsonFromFile(const FString& FilePath)
{
	Specs.Reset();
	Frames.Reset();
	Segments.Reset();
	LastAppliedFrame = INDEX_NONE;
	LastSegmentLabel.Reset();
	DurationSec = 0.0f;
	FPS = 60.0f;

	FString JsonText;
	if (!FFileHelper::LoadFileToString(JsonText, *FilePath))
	{
		ShowDebugMessage(FString::Printf(TEXT("ControlRig value JSON read failed: %s"), *FilePath), FColor::Red);
		return false;
	}

	TSharedPtr<FJsonObject> RootObject;
	const TSharedRef<TJsonReader<>> Reader = TJsonReaderFactory<>::Create(JsonText);
	if (!FJsonSerializer::Deserialize(Reader, RootObject) || !RootObject.IsValid())
	{
		ShowDebugMessage(FString::Printf(TEXT("ControlRig value JSON parse failed: %s"), *FilePath), FColor::Red);
		return false;
	}

	double NumberValue = 60.0;
	if (RootObject->TryGetNumberField(TEXT("fps"), NumberValue))
	{
		FPS = FMath::Max(1.0f, static_cast<float>(NumberValue));
	}

	const TArray<TSharedPtr<FJsonValue>>* SpecValues = nullptr;
	if (!RootObject->TryGetArrayField(TEXT("control_specs"), SpecValues))
	{
		ShowDebugMessage(TEXT("ControlRig value JSON has no control_specs array."), FColor::Red);
		return false;
	}

	for (const TSharedPtr<FJsonValue>& SpecValue : *SpecValues)
	{
		const TSharedPtr<FJsonObject> SpecObject = SpecValue.IsValid() ? SpecValue->AsObject() : nullptr;
		if (!SpecObject.IsValid())
		{
			continue;
		}

		FString NameText;
		FString TypeText;
		if (!SpecObject->TryGetStringField(TEXT("name"), NameText) || NameText.IsEmpty())
		{
			continue;
		}
		SpecObject->TryGetStringField(TEXT("type"), TypeText);

		FMetaTeacherControlRigValueSpec Spec;
		Spec.ControlName = FName(*NameText);
		Spec.ValueType = TypeText.Equals(TEXT("vector2d"), ESearchCase::IgnoreCase)
			? EMetaTeacherControlRigValueType::Vector2D
			: EMetaTeacherControlRigValueType::Float;
		Specs.Add(Spec);
	}

	const TArray<TSharedPtr<FJsonValue>>* SegmentValues = nullptr;
	if (RootObject->TryGetArrayField(TEXT("segments"), SegmentValues))
	{
		for (const TSharedPtr<FJsonValue>& SegmentValue : *SegmentValues)
		{
			const TSharedPtr<FJsonObject> SegmentObject = SegmentValue.IsValid() ? SegmentValue->AsObject() : nullptr;
			if (!SegmentObject.IsValid())
			{
				continue;
			}

			FMetaTeacherControlRigValueSegment Segment;
			SegmentObject->TryGetStringField(TEXT("label"), Segment.Label);
			NumberValue = 0.0;
			if (SegmentObject->TryGetNumberField(TEXT("start_frame"), NumberValue))
			{
				Segment.StartFrame = FMath::Max(0, static_cast<int32>(NumberValue));
			}
			NumberValue = 0.0;
			if (SegmentObject->TryGetNumberField(TEXT("end_frame"), NumberValue))
			{
				Segment.EndFrame = FMath::Max(Segment.StartFrame, static_cast<int32>(NumberValue));
			}
			Segments.Add(Segment);
		}
	}

	const TArray<TSharedPtr<FJsonValue>>* FrameValues = nullptr;
	if (!RootObject->TryGetArrayField(TEXT("frames"), FrameValues))
	{
		ShowDebugMessage(TEXT("ControlRig value JSON has no frames array."), FColor::Red);
		return false;
	}

	for (const TSharedPtr<FJsonValue>& FrameValue : *FrameValues)
	{
		const TArray<TSharedPtr<FJsonValue>>* ValueArray = nullptr;
		if (!FrameValue.IsValid() || !FrameValue->TryGetArray(ValueArray) || !ValueArray)
		{
			continue;
		}

		FMetaTeacherControlRigValueFrame Frame;
		for (const TSharedPtr<FJsonValue>& Value : *ValueArray)
		{
			double RawValue = 0.0;
			if (Value.IsValid())
			{
				Value->TryGetNumber(RawValue);
			}
			Frame.Values.Add(static_cast<float>(RawValue));
		}
		Frames.Add(Frame);
	}

	DurationSec = FPS > 0.0f ? static_cast<float>(Frames.Num()) / FPS : 0.0f;
	JsonPath = FilePath;
	ShowDebugMessage(
		FString::Printf(TEXT("Loaded ControlRig value JSON: specs=%d frames=%d fps=%.1f duration=%.2fs"), Specs.Num(), Frames.Num(), FPS, DurationSec),
		FColor::Green);
	return Specs.Num() > 0 && Frames.Num() > 0;
}

void AMetaTeacherControlRigValueJsonPlayer::StartPlayback()
{
	PlaybackTimeSec = 0.0f;
	LastAppliedFrame = INDEX_NONE;
	LastSegmentLabel.Reset();
	bPlaying = Specs.Num() > 0 && Frames.Num() > 0;
	if (bPlaying)
	{
		ApplyFrameIndex(0);
		ShowDebugMessage(TEXT("ControlRig value playback started."), FColor::Green);
	}
}

void AMetaTeacherControlRigValueJsonPlayer::StopPlayback()
{
	bPlaying = false;
	ShowDebugMessage(TEXT("ControlRig value playback stopped."), FColor::Yellow);
}

void AMetaTeacherControlRigValueJsonPlayer::ResetPlayback()
{
	PlaybackTimeSec = 0.0f;
	LastAppliedFrame = INDEX_NONE;
	LastSegmentLabel.Reset();
}

bool AMetaTeacherControlRigValueJsonPlayer::ReloadAndPlay()
{
	if (!LoadJsonFromFile(JsonPath))
	{
		return false;
	}
	StartPlayback();
	return true;
}

bool AMetaTeacherControlRigValueJsonPlayer::ApplyFrameIndex(int32 FrameIndex)
{
	if (!Frames.IsValidIndex(FrameIndex))
	{
		return false;
	}

	UControlRigComponent* ControlRigComponent = ResolveControlRigComponent();
	if (!ControlRigComponent)
	{
		ShowDebugMessage(TEXT("ControlRig component not found for value playback."), FColor::Red);
		return false;
	}

	const FMetaTeacherControlRigValueFrame& Frame = Frames[FrameIndex];
	int32 Cursor = 0;
	int32 Writes = 0;
	for (const FMetaTeacherControlRigValueSpec& Spec : Specs)
	{
		if (Spec.ValueType == EMetaTeacherControlRigValueType::Vector2D)
		{
			if (Cursor + 1 >= Frame.Values.Num())
			{
				break;
			}
			const FVector2D Value(Frame.Values[Cursor] * GlobalValueScale, Frame.Values[Cursor + 1] * GlobalValueScale);
			ControlRigComponent->SetControlVector2D(Spec.ControlName, Value);
			Cursor += 2;
			Writes += 1;
		}
		else
		{
			if (Cursor >= Frame.Values.Num())
			{
				break;
			}
			ControlRigComponent->SetControlFloat(Spec.ControlName, Frame.Values[Cursor] * GlobalValueScale);
			Cursor += 1;
			Writes += 1;
		}
	}

	ControlRigComponent->Update(0.0f);
	LastAppliedFrame = FrameIndex;
	const FString SegmentLabel = SegmentLabelForFrame(FrameIndex);
	if (SegmentLabel != LastSegmentLabel)
	{
		LastSegmentLabel = SegmentLabel;
		ShowDebugMessage(
			FString::Printf(TEXT("ControlRig value segment: %s frame=%d writes=%d"), *SegmentLabel, FrameIndex, Writes),
			FColor::Cyan);
	}
	return true;
}

bool AMetaTeacherControlRigValueJsonPlayer::IsPlaying() const
{
	return bPlaying;
}

int32 AMetaTeacherControlRigValueJsonPlayer::GetLoadedFrameCount() const
{
	return Frames.Num();
}

float AMetaTeacherControlRigValueJsonPlayer::GetDurationSec() const
{
	return DurationSec;
}

FString AMetaTeacherControlRigValueJsonPlayer::GetCurrentSegmentLabel() const
{
	return LastSegmentLabel;
}

UControlRigComponent* AMetaTeacherControlRigValueJsonPlayer::ResolveControlRigComponent()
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
			if (ControlRigComponentName.IsNone() || Component->GetFName() == ControlRigComponentName || Component->GetName().Contains(ControlRigComponentName.ToString()))
			{
				CachedControlRigComponent = Component;
				ShowDebugMessage(
					FString::Printf(TEXT("Resolved ControlRig value target: %s.%s"), *ActorText, *Component->GetName()),
					FColor::Green);
				return Component;
			}
		}
	}

	return nullptr;
}

void AMetaTeacherControlRigValueJsonPlayer::ShowDebugMessage(const FString& Message, const FColor& Color) const
{
	UE_LOG(LogTemp, Log, TEXT("[MetaTeacherControlRigValue] %s"), *Message);
	if (bShowDebugMessages && GEngine)
	{
		GEngine->AddOnScreenDebugMessage(-1, 2.5f, Color, FString::Printf(TEXT("ControlRigValue: %s"), *Message));
	}
}

FString AMetaTeacherControlRigValueJsonPlayer::SegmentLabelForFrame(int32 FrameIndex) const
{
	for (const FMetaTeacherControlRigValueSegment& Segment : Segments)
	{
		if (FrameIndex >= Segment.StartFrame && FrameIndex < Segment.EndFrame)
		{
			return Segment.Label.IsEmpty() ? TEXT("unnamed") : Segment.Label;
		}
	}
	return TEXT("unknown");
}
