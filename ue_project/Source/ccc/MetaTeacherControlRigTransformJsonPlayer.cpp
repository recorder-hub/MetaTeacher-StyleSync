#include "MetaTeacherControlRigTransformJsonPlayer.h"

#include "ControlRigComponent.h"
#include "Dom/JsonObject.h"
#include "Engine/Engine.h"
#include "Engine/World.h"
#include "HAL/FileManager.h"
#include "Kismet/GameplayStatics.h"
#include "Misc/FileHelper.h"
#include "Serialization/JsonReader.h"
#include "Serialization/JsonSerializer.h"

AMetaTeacherControlRigTransformJsonPlayer::AMetaTeacherControlRigTransformJsonPlayer()
{
	PrimaryActorTick.bCanEverTick = true;
	PrimaryActorTick.TickGroup = TG_PostUpdateWork;
}

void AMetaTeacherControlRigTransformJsonPlayer::BeginPlay()
{
	Super::BeginPlay();

	if (bAutoLoadAndPlayOnBeginPlay)
	{
		ReloadAndPlay();
	}
}

void AMetaTeacherControlRigTransformJsonPlayer::Tick(float DeltaSeconds)
{
	Super::Tick(DeltaSeconds);

	if (!bPlaying || Frames.Num() == 0 || FPS <= 0.0f)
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
	if (bInterpolateFrames || bEnableOutputSmoothing)
	{
		const float ExactFrameIndex = FMath::Clamp(PlaybackTimeSec * FPS, 0.0f, static_cast<float>(Frames.Num() - 1));
		ApplyFrameAtTime(ExactFrameIndex, DeltaSeconds);
	}
	else if (FrameIndex != LastAppliedFrame)
	{
		ApplyFrameIndex(FrameIndex);
	}
}

bool AMetaTeacherControlRigTransformJsonPlayer::LoadJsonFromFile(const FString& FilePath)
{
	Frames.Reset();
	Segments.Reset();
	SmoothedControlTransforms.Reset();
	LastAppliedFrame = INDEX_NONE;
	LastSegmentLabel.Reset();
	DurationSec = 0.0f;
	FPS = 60.0f;

	FString JsonText;
	if (!FFileHelper::LoadFileToString(JsonText, *FilePath))
	{
		ShowDebugMessage(FString::Printf(TEXT("ControlRig JSON read failed: %s"), *FilePath), FColor::Red);
		return false;
	}

	TSharedPtr<FJsonObject> RootObject;
	const TSharedRef<TJsonReader<>> Reader = TJsonReaderFactory<>::Create(JsonText);
	if (!FJsonSerializer::Deserialize(Reader, RootObject) || !RootObject.IsValid())
	{
		ShowDebugMessage(FString::Printf(TEXT("ControlRig JSON parse failed: %s"), *FilePath), FColor::Red);
		return false;
	}

	double NumberValue = 60.0;
	if (RootObject->TryGetNumberField(TEXT("fps"), NumberValue))
	{
		FPS = FMath::Max(1.0f, static_cast<float>(NumberValue));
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

			FMetaTeacherControlRigTransformSegment Segment;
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
		ShowDebugMessage(TEXT("ControlRig JSON has no frames array."), FColor::Red);
		return false;
	}

	for (const TSharedPtr<FJsonValue>& FrameValue : *FrameValues)
	{
		const TSharedPtr<FJsonObject> FrameObject = FrameValue.IsValid() ? FrameValue->AsObject() : nullptr;
		if (!FrameObject.IsValid())
		{
			continue;
		}

		FMetaTeacherControlRigTransformFrame Frame;
		for (const TPair<FString, TSharedPtr<FJsonValue>>& Pair : FrameObject->Values)
		{
			const TSharedPtr<FJsonObject> CommandObject = Pair.Value.IsValid() ? Pair.Value->AsObject() : nullptr;
			if (!CommandObject.IsValid())
			{
				continue;
			}

			FMetaTeacherControlRigTransformCommand Command;
			Command.ControlName = FName(*Pair.Key);
			ParseVector(CommandObject, TEXT("location"), FVector::ZeroVector, Command.Location);
			ParseRotator(CommandObject, TEXT("rotation"), FRotator::ZeroRotator, Command.Rotation);
			ParseVector(CommandObject, TEXT("scale"), FVector::OneVector, Command.Scale);
			Frame.Commands.Add(Command);
		}
		Frames.Add(Frame);
	}

	DurationSec = FPS > 0.0f ? static_cast<float>(Frames.Num()) / FPS : 0.0f;
	JsonPath = FilePath;
	ShowDebugMessage(
		FString::Printf(TEXT("Loaded ControlRig Transform JSON: frames=%d fps=%.1f duration=%.2fs"), Frames.Num(), FPS, DurationSec),
		FColor::Green);
	return Frames.Num() > 0;
}

void AMetaTeacherControlRigTransformJsonPlayer::StartPlayback()
{
	PlaybackTimeSec = 0.0f;
	LastAppliedFrame = INDEX_NONE;
	LastSegmentLabel.Reset();
	SmoothedControlTransforms.Reset();
	bPlaying = Frames.Num() > 0;
	if (bPlaying)
	{
		ApplyFrameIndex(0);
		ShowDebugMessage(TEXT("ControlRig Transform playback started."), FColor::Green);
	}
}

void AMetaTeacherControlRigTransformJsonPlayer::StopPlayback()
{
	bPlaying = false;
	ShowDebugMessage(TEXT("ControlRig Transform playback stopped."), FColor::Yellow);
}

void AMetaTeacherControlRigTransformJsonPlayer::ResetPlayback()
{
	PlaybackTimeSec = 0.0f;
	LastAppliedFrame = INDEX_NONE;
	LastSegmentLabel.Reset();
	SmoothedControlTransforms.Reset();
}

bool AMetaTeacherControlRigTransformJsonPlayer::ReloadAndPlay()
{
	if (!LoadJsonFromFile(JsonPath))
	{
		return false;
	}
	StartPlayback();
	return true;
}

bool AMetaTeacherControlRigTransformJsonPlayer::ApplyFrameIndex(int32 FrameIndex)
{
	return ApplyFrameAtTime(static_cast<float>(FrameIndex), 0.0f);
}

bool AMetaTeacherControlRigTransformJsonPlayer::ApplyFrameAtTime(float ExactFrameIndex, float DeltaSeconds)
{
	if (Frames.Num() <= 0)
	{
		return false;
	}

	UControlRigComponent* ControlRigComponent = ResolveControlRigComponent();
	if (!ControlRigComponent)
	{
		ShowDebugMessage(TEXT("ControlRig component not found."), FColor::Red);
		return false;
	}

	const EControlRigComponentSpace Space = bUseWorldSpace ? EControlRigComponentSpace::WorldSpace : EControlRigComponentSpace::LocalSpace;
	const int32 FrameIndex = FMath::Clamp(FMath::FloorToInt(ExactFrameIndex), 0, Frames.Num() - 1);
	const int32 NextFrameIndex = FMath::Clamp(FrameIndex + 1, 0, Frames.Num() - 1);
	const float InterpAlpha = bInterpolateFrames ? FMath::Clamp(ExactFrameIndex - static_cast<float>(FrameIndex), 0.0f, 1.0f) : 0.0f;
	const float SmoothAlpha = bEnableOutputSmoothing && DeltaSeconds > 0.0f
		? FMath::Clamp(1.0f - FMath::Exp(-OutputSmoothingSpeed * DeltaSeconds), 0.0f, 1.0f)
		: 1.0f;

	const FMetaTeacherControlRigTransformFrame& Frame = Frames[FrameIndex];
	const FMetaTeacherControlRigTransformFrame& NextFrame = Frames[NextFrameIndex];
	for (const FMetaTeacherControlRigTransformCommand& Command : Frame.Commands)
	{
		FVector Location = Command.Location;
		FRotator Rotation = Command.Rotation;
		FVector Scale = Command.Scale;

		if (InterpAlpha > 0.0f)
		{
			if (const FMetaTeacherControlRigTransformCommand* NextCommand = FindCommandInFrame(NextFrame, Command.ControlName))
			{
				Location = FMath::Lerp(Command.Location, NextCommand->Location, InterpAlpha);
				Scale = FMath::Lerp(Command.Scale, NextCommand->Scale, InterpAlpha);
				Rotation = FQuat::Slerp(Command.Rotation.Quaternion(), NextCommand->Rotation.Quaternion(), InterpAlpha).Rotator();
			}
		}

		FTransform TargetTransform(Rotation, Location, Scale);
		if (bEnableOutputSmoothing)
		{
			if (FTransform* PreviousTransform = SmoothedControlTransforms.Find(Command.ControlName))
			{
				const FVector SmoothedLocation = FMath::Lerp(PreviousTransform->GetLocation(), TargetTransform.GetLocation(), SmoothAlpha);
				const FVector SmoothedScale = FMath::Lerp(PreviousTransform->GetScale3D(), TargetTransform.GetScale3D(), SmoothAlpha);
				const FQuat SmoothedRotation = FQuat::Slerp(PreviousTransform->GetRotation(), TargetTransform.GetRotation(), SmoothAlpha);
				TargetTransform = FTransform(SmoothedRotation, SmoothedLocation, SmoothedScale);
			}
			SmoothedControlTransforms.Add(Command.ControlName, TargetTransform);
		}

		ControlRigComponent->SetControlTransform(Command.ControlName, TargetTransform, Space);
	}
	ControlRigComponent->Update(0.0f);

	LastAppliedFrame = FrameIndex;
	const FString SegmentLabel = SegmentLabelForFrame(FrameIndex);
	if (SegmentLabel != LastSegmentLabel)
	{
		LastSegmentLabel = SegmentLabel;
		ShowDebugMessage(
			FString::Printf(TEXT("ControlRig segment: %s frame=%d commands=%d"), *SegmentLabel, FrameIndex, Frame.Commands.Num()),
			FColor::Cyan);
	}
	return true;
}

const FMetaTeacherControlRigTransformCommand* AMetaTeacherControlRigTransformJsonPlayer::FindCommandInFrame(const FMetaTeacherControlRigTransformFrame& Frame, FName ControlName) const
{
	for (const FMetaTeacherControlRigTransformCommand& Command : Frame.Commands)
	{
		if (Command.ControlName == ControlName)
		{
			return &Command;
		}
	}
	return nullptr;
}

bool AMetaTeacherControlRigTransformJsonPlayer::IsPlaying() const
{
	return bPlaying;
}

int32 AMetaTeacherControlRigTransformJsonPlayer::GetLoadedFrameCount() const
{
	return Frames.Num();
}

float AMetaTeacherControlRigTransformJsonPlayer::GetDurationSec() const
{
	return DurationSec;
}

FString AMetaTeacherControlRigTransformJsonPlayer::GetCurrentSegmentLabel() const
{
	return LastSegmentLabel;
}

UControlRigComponent* AMetaTeacherControlRigTransformJsonPlayer::ResolveControlRigComponent()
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
					FString::Printf(TEXT("Resolved ControlRig: %s.%s"), *ActorText, *Component->GetName()),
					FColor::Green);
				return Component;
			}
		}
	}

	return nullptr;
}

void AMetaTeacherControlRigTransformJsonPlayer::ShowDebugMessage(const FString& Message, const FColor& Color) const
{
	UE_LOG(LogTemp, Log, TEXT("[MetaTeacherControlRigTransform] %s"), *Message);
	if (bShowDebugMessages && GEngine)
	{
		GEngine->AddOnScreenDebugMessage(-1, 2.5f, Color, FString::Printf(TEXT("ControlRigJSON: %s"), *Message));
	}
}

bool AMetaTeacherControlRigTransformJsonPlayer::ParseVector(const TSharedPtr<FJsonObject>& Object, const TCHAR* FieldName, const FVector& DefaultValue, FVector& OutValue) const
{
	OutValue = DefaultValue;
	if (!Object.IsValid())
	{
		return false;
	}

	const TArray<TSharedPtr<FJsonValue>>* Values = nullptr;
	if (!Object->TryGetArrayField(FieldName, Values) || !Values || Values->Num() < 3)
	{
		return false;
	}

	double X = DefaultValue.X;
	double Y = DefaultValue.Y;
	double Z = DefaultValue.Z;
	(*Values)[0]->TryGetNumber(X);
	(*Values)[1]->TryGetNumber(Y);
	(*Values)[2]->TryGetNumber(Z);
	OutValue = FVector(static_cast<float>(X), static_cast<float>(Y), static_cast<float>(Z));
	return true;
}

bool AMetaTeacherControlRigTransformJsonPlayer::ParseRotator(const TSharedPtr<FJsonObject>& Object, const TCHAR* FieldName, const FRotator& DefaultValue, FRotator& OutValue) const
{
	FVector VectorValue(DefaultValue.Roll, DefaultValue.Pitch, DefaultValue.Yaw);
	if (!ParseVector(Object, FieldName, VectorValue, VectorValue))
	{
		OutValue = DefaultValue;
		return false;
	}
	OutValue = FRotator(VectorValue.Y, VectorValue.Z, VectorValue.X);
	return true;
}

FString AMetaTeacherControlRigTransformJsonPlayer::SegmentLabelForFrame(int32 FrameIndex) const
{
	for (const FMetaTeacherControlRigTransformSegment& Segment : Segments)
	{
		if (FrameIndex >= Segment.StartFrame && FrameIndex < Segment.EndFrame)
		{
			return Segment.Label.IsEmpty() ? TEXT("unnamed") : Segment.Label;
		}
	}
	return TEXT("unknown");
}
