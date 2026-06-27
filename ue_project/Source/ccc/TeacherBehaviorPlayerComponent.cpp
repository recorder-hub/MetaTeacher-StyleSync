#include "TeacherBehaviorPlayerComponent.h"

#include "Animation/AnimInstance.h"
#include "AnimNodes/AnimNode_ModifyCurve.h"
#include "Components/SkeletalMeshComponent.h"
#include "Dom/JsonObject.h"
#include "Engine/Engine.h"
#include "Engine/World.h"
#include "HAL/FileManager.h"
#include "Misc/FileHelper.h"
#include "Serialization/JsonReader.h"
#include "Serialization/JsonSerializer.h"
#include "UObject/UnrealType.h"

UTeacherBehaviorPlayerComponent::UTeacherBehaviorPlayerComponent()
{
	PrimaryComponentTick.bCanEverTick = true;
	PrimaryComponentTick.TickGroup = TG_PostUpdateWork;
}

void UTeacherBehaviorPlayerComponent::BeginPlay()
{
	Super::BeginPlay();

	CachedFaceComponent = FindOwnerFaceComponent();
	ScheduleNextIdleBlink();

	if (bAutoLoadDefaultPlanOnBeginPlay && !DefaultBehaviorPlanPath.IsEmpty())
	{
		FDateTime CurrentTimestamp = FDateTime::MinValue();
		if (GetBehaviorPlanFileTimestamp(DefaultBehaviorPlanPath, CurrentTimestamp))
		{
			LastPlanFileTimestamp = CurrentTimestamp;
			if (LoadBehaviorPlanFromFile(DefaultBehaviorPlanPath))
			{
				StartBehaviorPlan();
			}
		}
	}

	DriveFaceAnimInstanceVariables();
}

void UTeacherBehaviorPlayerComponent::TickComponent(float DeltaTime, ELevelTick TickType, FActorComponentTickFunction* ThisTickFunction)
{
	Super::TickComponent(DeltaTime, TickType, ThisTickFunction);

	PollDefaultBehaviorPlanFile(DeltaTime);

	if (!bIsPlaying)
	{
		ClearAlphas();
		UpdateIdleBlink(DeltaTime);
		DriveFaceAnimInstanceVariables();
		return;
	}

	PlaybackTimeSec += DeltaTime;

	if (PlanDurationSec > 0.0f && PlaybackTimeSec > PlanDurationSec)
	{
		StopBehaviorPlan();
		ClearAlphas();
		DriveFaceAnimInstanceVariables();
		return;
	}

	ClearAlphas();

	for (const FTeacherBehaviorEvent& Event : Events)
	{
		const float Alpha = EvaluateEventAlpha(Event, PlaybackTimeSec);
		if (Alpha > 0.0f)
		{
			ApplyEventAlpha(Event, Alpha);
		}
	}

	BlinkAlpha = FMath::Clamp(BlinkAlpha, 0.0f, 1.0f);
	SmileAlpha = FMath::Clamp(SmileAlpha, 0.0f, 1.0f);
	BrowAlpha = FMath::Clamp(BrowAlpha, 0.0f, 1.0f);

	DriveFaceAnimInstanceVariables();
}

bool UTeacherBehaviorPlayerComponent::LoadBehaviorPlanFromFile(const FString& FilePath)
{
	Events.Reset();
	Warnings.Reset();
	KnownModifyCurveNames.Reset();
	ActiveModifyCurveValues.Reset();
	PlanDurationSec = 0.0f;
	PlaybackTimeSec = 0.0f;
	bIsPlaying = false;
	ClearAlphas();

	FString JsonText;
	if (!FFileHelper::LoadFileToString(JsonText, *FilePath))
	{
		Warnings.Add(FString::Printf(TEXT("Failed to read behavior plan file: %s"), *FilePath));
		return false;
	}

	TSharedPtr<FJsonObject> RootObject;
	const TSharedRef<TJsonReader<>> Reader = TJsonReaderFactory<>::Create(JsonText);
	if (!FJsonSerializer::Deserialize(Reader, RootObject) || !RootObject.IsValid())
	{
		Warnings.Add(FString::Printf(TEXT("Failed to parse behavior plan JSON: %s"), *FilePath));
		return false;
	}

	double DurationValue = 0.0;
	if (RootObject->TryGetNumberField(TEXT("duration_sec"), DurationValue))
	{
		PlanDurationSec = FMath::Max(0.0f, static_cast<float>(DurationValue));
	}
	else
	{
		Warnings.Add(TEXT("Missing duration_sec; plan duration will be derived from event end times."));
	}

	const TArray<TSharedPtr<FJsonValue>>* WarningValues = nullptr;
	if (RootObject->TryGetArrayField(TEXT("warnings"), WarningValues))
	{
		for (const TSharedPtr<FJsonValue>& WarningValue : *WarningValues)
		{
			FString WarningText;
			if (WarningValue.IsValid() && WarningValue->TryGetString(WarningText))
			{
				Warnings.Add(WarningText);
			}
		}
	}

	const TArray<TSharedPtr<FJsonValue>>* EventValues = nullptr;
	if (!RootObject->TryGetArrayField(TEXT("face_events"), EventValues) && !RootObject->TryGetArrayField(TEXT("events"), EventValues))
	{
		Warnings.Add(TEXT("Missing face_events/events array."));
		return false;
	}

	float MaxEventEndSec = 0.0f;
	for (const TSharedPtr<FJsonValue>& EventValue : *EventValues)
	{
		if (!EventValue.IsValid())
		{
			Warnings.Add(TEXT("Skipping non-object event entry."));
			continue;
		}

		const TSharedPtr<FJsonObject> EventObject = EventValue->AsObject();
		if (!EventObject.IsValid())
		{
			Warnings.Add(TEXT("Skipping non-object event entry."));
			continue;
		}

		FTeacherBehaviorEvent Event;

		EventObject->TryGetStringField(TEXT("event_type"), Event.EventType);
		EventObject->TryGetStringField(TEXT("source_reason"), Event.SourceReason);

		const TArray<TSharedPtr<FJsonValue>>* CurveValues = nullptr;
		if (EventObject->TryGetArrayField(TEXT("curve_names"), CurveValues))
		{
			for (const TSharedPtr<FJsonValue>& CurveValue : *CurveValues)
			{
				FString CurveName;
				if (CurveValue.IsValid() && CurveValue->TryGetString(CurveName))
				{
					Event.CurveNames.Add(CurveName);
					if (!CurveName.IsEmpty())
					{
						KnownModifyCurveNames.Add(FName(*CurveName));
					}
				}
			}
		}

		double NumberValue = 0.0;
		if (EventObject->TryGetNumberField(TEXT("start_sec"), NumberValue))
		{
			Event.StartSec = FMath::Max(0.0f, static_cast<float>(NumberValue));
		}

		NumberValue = 0.0;
		if (EventObject->TryGetNumberField(TEXT("duration_sec"), NumberValue))
		{
			Event.DurationSec = static_cast<float>(NumberValue);
		}

		NumberValue = 1.0;
		if (EventObject->TryGetNumberField(TEXT("peak_value"), NumberValue))
		{
			Event.PeakValue = FMath::Clamp(static_cast<float>(NumberValue), 0.0f, 1.0f);
		}
		else
		{
			Event.PeakValue = 1.0f;
		}

		NumberValue = 0.0;
		const bool bHasAttackSec = EventObject->TryGetNumberField(TEXT("attack_sec"), NumberValue);
		if (bHasAttackSec)
		{
			Event.AttackSec = FMath::Max(0.0f, static_cast<float>(NumberValue));
		}

		NumberValue = 0.0;
		const bool bHasReleaseSec = EventObject->TryGetNumberField(TEXT("release_sec"), NumberValue);
		if (bHasReleaseSec)
		{
			Event.ReleaseSec = FMath::Max(0.0f, static_cast<float>(NumberValue));
		}

		if (Event.DurationSec <= 0.0f)
		{
			Warnings.Add(FString::Printf(TEXT("Skipping event with non-positive duration: %s"), *Event.EventType));
			continue;
		}

		if (!bHasAttackSec || !bHasReleaseSec)
		{
			float DefaultAttackSec = 0.0f;
			float DefaultReleaseSec = 0.0f;

			if (EventDrivesBlink(Event))
			{
				DefaultAttackSec = Event.DurationSec * 0.4f;
				DefaultReleaseSec = Event.DurationSec * 0.6f;
			}
			else if (EventDrivesSmile(Event))
			{
				DefaultAttackSec = FMath::Min(0.3f, Event.DurationSec * 0.2f);
				DefaultReleaseSec = FMath::Min(0.4f, Event.DurationSec * 0.25f);
			}
			else if (EventDrivesBrow(Event))
			{
				DefaultAttackSec = Event.DurationSec * 0.35f;
				DefaultReleaseSec = Event.DurationSec * 0.45f;
			}

			if (!bHasAttackSec)
			{
				Event.AttackSec = DefaultAttackSec;
			}
			if (!bHasReleaseSec)
			{
				Event.ReleaseSec = DefaultReleaseSec;
			}
		}

		MaxEventEndSec = FMath::Max(MaxEventEndSec, Event.StartSec + Event.DurationSec);
		Events.Add(Event);
	}

	if (PlanDurationSec <= 0.0f)
	{
		PlanDurationSec = MaxEventEndSec;
	}

	if (Events.Num() == 0)
	{
		Warnings.Add(TEXT("No valid behavior events were loaded."));
		return false;
	}

	return true;
}

void UTeacherBehaviorPlayerComponent::PollDefaultBehaviorPlanFile(float DeltaTime)
{
	if (!bAutoReloadAndPlayOnPlanFileChange || DefaultBehaviorPlanPath.IsEmpty())
	{
		return;
	}

	TimeUntilNextPlanPollSec -= DeltaTime;
	if (TimeUntilNextPlanPollSec > 0.0f)
	{
		return;
	}
	TimeUntilNextPlanPollSec = FMath::Max(0.05f, PlanFilePollIntervalSec);

	FDateTime CurrentTimestamp = FDateTime::MinValue();
	if (!GetBehaviorPlanFileTimestamp(DefaultBehaviorPlanPath, CurrentTimestamp))
	{
		return;
	}

	if (CurrentTimestamp == LastPlanFileTimestamp)
	{
		return;
	}

	if (LoadBehaviorPlanFromFile(DefaultBehaviorPlanPath))
	{
		LastPlanFileTimestamp = CurrentTimestamp;
		StartBehaviorPlan();
	}
}

bool UTeacherBehaviorPlayerComponent::GetBehaviorPlanFileTimestamp(const FString& FilePath, FDateTime& OutTimestamp) const
{
	OutTimestamp = IFileManager::Get().GetTimeStamp(*FilePath);
	return OutTimestamp.GetTicks() > 0;
}

USkeletalMeshComponent* UTeacherBehaviorPlayerComponent::FindOwnerFaceComponent() const
{
	AActor* Owner = GetOwner();
	if (!IsValid(Owner))
	{
		return nullptr;
	}

	TArray<USkeletalMeshComponent*> MeshComponents;
	Owner->GetComponents<USkeletalMeshComponent>(MeshComponents);
	USkeletalMeshComponent* FirstValidComponent = nullptr;
	USkeletalMeshComponent* FaceLikeComponent = nullptr;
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

		if (UAnimInstance* AnimInstance = MeshComponent->GetAnimInstance())
		{
			if (FindLooseFloatProperty(AnimInstance, BlinkAlphaVariableName) ||
				FindLooseFloatProperty(AnimInstance, SmileAlphaVariableName) ||
				FindLooseFloatProperty(AnimInstance, BrowAlphaVariableName))
			{
				return MeshComponent;
			}

			const FString AnimClassName = AnimInstance->GetClass() ? AnimInstance->GetClass()->GetName() : FString();
			if (!FaceLikeComponent && AnimClassName.Contains(TEXT("face"), ESearchCase::IgnoreCase))
			{
				FaceLikeComponent = MeshComponent;
			}
		}

		if (UAnimInstance* PostProcessInstance = MeshComponent->GetPostProcessInstance())
		{
			if (FindLooseFloatProperty(PostProcessInstance, BlinkAlphaVariableName) ||
				FindLooseFloatProperty(PostProcessInstance, SmileAlphaVariableName) ||
				FindLooseFloatProperty(PostProcessInstance, BrowAlphaVariableName))
			{
				return MeshComponent;
			}

			const FString AnimClassName = PostProcessInstance->GetClass() ? PostProcessInstance->GetClass()->GetName() : FString();
			if (!FaceLikeComponent && AnimClassName.Contains(TEXT("face"), ESearchCase::IgnoreCase))
			{
				FaceLikeComponent = MeshComponent;
			}
		}
	}

	return FaceLikeComponent ? FaceLikeComponent : FirstValidComponent;
}

void UTeacherBehaviorPlayerComponent::DriveFaceAnimInstanceVariables()
{
	if (!bDriveFaceAnimInstanceVariables)
	{
		return;
	}

	if (!CachedFaceComponent.IsValid())
	{
		CachedFaceComponent = FindOwnerFaceComponent();
	}

	const bool bWroteBlink = SetFaceAnimInstanceFloatVariable(BlinkAlphaVariableName, BlinkAlpha);
	const bool bWroteSmile = SetFaceAnimInstanceFloatVariable(SmileAlphaVariableName, SmileAlpha);
	const bool bWroteBrow = SetFaceAnimInstanceFloatVariable(BrowAlphaVariableName, BrowAlpha);
	const bool bWroteModifyCurve = DriveModifyCurveNodeValues();
	if (bShowDebugMessages && (BlinkAlpha > 0.01f || SmileAlpha > 0.01f || BrowAlpha > 0.01f))
	{
		ShowDebugMessage(
			FString::Printf(TEXT("TeacherBehavior: blink %.2f(%d) smile %.2f(%d) brow %.2f(%d) curve(%d)"),
				BlinkAlpha, bWroteBlink ? 1 : 0,
				SmileAlpha, bWroteSmile ? 1 : 0,
				BrowAlpha, bWroteBrow ? 1 : 0,
				bWroteModifyCurve ? 1 : 0),
			bWroteBlink || bWroteSmile || bWroteBrow || bWroteModifyCurve ? FColor::Green : FColor::Red);
	}
}

bool UTeacherBehaviorPlayerComponent::DriveModifyCurveNodeValues() const
{
	if (!bDriveModifyCurveNodeValues || KnownModifyCurveNames.Num() == 0)
	{
		return false;
	}

	bool bWroteAny = false;
	for (const FName& CurveName : KnownModifyCurveNames)
	{
		if (CurveName.IsNone())
		{
			continue;
		}

		const float* ActiveValue = ActiveModifyCurveValues.Find(CurveName);
		const float Value = ActiveValue ? *ActiveValue : 0.0f;
		bWroteAny |= SetModifyCurveAnimInstanceVariables(CurveName, Value);
		bWroteAny |= SetModifyCurveNodeValue(CurveName, Value);
	}

	return bWroteAny;
}

bool UTeacherBehaviorPlayerComponent::SetFaceAnimInstanceFloatVariable(const FName& VariableName, float Value) const
{
	if (VariableName.IsNone())
	{
		return false;
	}

	USkeletalMeshComponent* FaceComponent = CachedFaceComponent.Get();
	if (!IsValid(FaceComponent))
	{
		return false;
	}

	auto WriteFloatToAnimInstance = [this, &VariableName, Value](UAnimInstance* AnimInstance) -> bool
	{
		if (!IsValid(AnimInstance))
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
			static_cast<double>(FMath::Clamp(Value, 0.0f, 1.0f)));
		return true;
	};

	const bool bWroteMain = WriteFloatToAnimInstance(FaceComponent->GetAnimInstance());
	const bool bWrotePostProcess = WriteFloatToAnimInstance(FaceComponent->GetPostProcessInstance());
	return bWroteMain || bWrotePostProcess;
}

bool UTeacherBehaviorPlayerComponent::SetModifyCurveAnimInstanceVariables(const FName& CurveName, float Value) const
{
	if (CurveName.IsNone())
	{
		return false;
	}

	const FString CurveNameText = CurveName.ToString();
	const FName AlphaVariableName(*FString::Printf(TEXT("%sAlpha"), *CurveNameText));
	return
		SetFaceAnimInstanceFloatVariable(AlphaVariableName, Value) |
		SetFaceAnimInstanceFloatVariable(CurveName, Value);
}

bool UTeacherBehaviorPlayerComponent::SetModifyCurveNodeValue(const FName& CurveName, float Value) const
{
	if (CurveName.IsNone())
	{
		return false;
	}

	USkeletalMeshComponent* FaceComponent = CachedFaceComponent.Get();
	if (!IsValid(FaceComponent))
	{
		return false;
	}

	const float CurveValue = FMath::Clamp(Value, 0.0f, 1.0f);
	auto WriteCurveToAnimInstance = [&CurveName, CurveValue](UAnimInstance* AnimInstance) -> bool
	{
		if (!IsValid(AnimInstance))
		{
			return false;
		}

		bool bWroteAny = false;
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
			for (int32 Index = 0; Index < ModifyCurveNode->CurveNames.Num(); ++Index)
			{
				if (ModifyCurveNode->CurveNames[Index] == CurveName && ModifyCurveNode->CurveValues.IsValidIndex(Index))
				{
					ModifyCurveNode->CurveValues[Index] = CurveValue;
					break;
				}
			}
			bWroteAny = true;
		}
		return bWroteAny;
	};

	const bool bWroteMain = WriteCurveToAnimInstance(FaceComponent->GetAnimInstance());
	const bool bWrotePostProcess = WriteCurveToAnimInstance(FaceComponent->GetPostProcessInstance());
	return bWroteMain || bWrotePostProcess;
}

FNumericProperty* UTeacherBehaviorPlayerComponent::FindLooseFloatProperty(UAnimInstance* AnimInstance, const FName& VariableName) const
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

FString UTeacherBehaviorPlayerComponent::NormalizeVariableName(const FString& Name)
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

void UTeacherBehaviorPlayerComponent::ShowDebugMessage(const FString& Message, const FColor& Color)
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

void UTeacherBehaviorPlayerComponent::StartBehaviorPlan()
{
	if (Events.Num() == 0)
	{
		Warnings.Add(TEXT("StartBehaviorPlan called with no loaded events."));
		return;
	}

	PlaybackTimeSec = 0.0f;
	ClearAlphas();
	bIdleBlinkActive = false;
	bIsPlaying = true;
}

void UTeacherBehaviorPlayerComponent::StopBehaviorPlan()
{
	bIsPlaying = false;
	ScheduleNextIdleBlink();
}

void UTeacherBehaviorPlayerComponent::ResetBehaviorPlan()
{
	PlaybackTimeSec = 0.0f;
	bIsPlaying = false;
	ClearAlphas();
	ScheduleNextIdleBlink();
}

float UTeacherBehaviorPlayerComponent::GetBlinkAlpha() const
{
	return BlinkAlpha;
}

float UTeacherBehaviorPlayerComponent::GetSmileAlpha() const
{
	return SmileAlpha;
}

float UTeacherBehaviorPlayerComponent::GetBrowAlpha() const
{
	return BrowAlpha;
}

bool UTeacherBehaviorPlayerComponent::IsBehaviorPlanPlaying() const
{
	return bIsPlaying;
}

float UTeacherBehaviorPlayerComponent::GetPlaybackTimeSec() const
{
	return PlaybackTimeSec;
}

float UTeacherBehaviorPlayerComponent::GetPlanDurationSec() const
{
	return PlanDurationSec;
}

int32 UTeacherBehaviorPlayerComponent::GetLoadedEventCount() const
{
	return Events.Num();
}

TArray<FString> UTeacherBehaviorPlayerComponent::GetWarnings() const
{
	return Warnings;
}

float UTeacherBehaviorPlayerComponent::EvaluateEventAlpha(const FTeacherBehaviorEvent& Event, float TimeSec) const
{
	const float EventStart = Event.StartSec;
	const float EventEnd = Event.StartSec + Event.DurationSec;
	if (TimeSec < EventStart || TimeSec > EventEnd || Event.DurationSec <= 0.0f)
	{
		return 0.0f;
	}

	float AttackSec = FMath::Max(0.0f, Event.AttackSec);
	float ReleaseSec = FMath::Max(0.0f, Event.ReleaseSec);
	const float EdgeSum = AttackSec + ReleaseSec;
	if (EdgeSum > Event.DurationSec && EdgeSum > KINDA_SMALL_NUMBER)
	{
		const float Scale = Event.DurationSec / EdgeSum;
		AttackSec *= Scale;
		ReleaseSec *= Scale;
	}

	const float Peak = FMath::Clamp(Event.PeakValue, 0.0f, 1.0f);
	const float LocalTime = TimeSec - EventStart;
	const float ReleaseStart = Event.DurationSec - ReleaseSec;

	if (AttackSec > KINDA_SMALL_NUMBER && LocalTime < AttackSec)
	{
		return Peak * SmoothStep01(LocalTime / AttackSec);
	}

	if (ReleaseSec > KINDA_SMALL_NUMBER && LocalTime > ReleaseStart)
	{
		return Peak * (1.0f - SmoothStep01((LocalTime - ReleaseStart) / ReleaseSec));
	}

	return Peak;
}

void UTeacherBehaviorPlayerComponent::ClearAlphas()
{
	BlinkAlpha = FMath::Clamp(NeutralBlinkAlpha, 0.0f, 0.3f);
	SmileAlpha = 0.0f;
	BrowAlpha = 0.0f;
	ActiveModifyCurveValues.Reset();
}

void UTeacherBehaviorPlayerComponent::UpdateIdleBlink(float DeltaTime)
{
	if (!bEnableIdleBlink)
	{
		bIdleBlinkActive = false;
		return;
	}

	if (!bIdleBlinkActive)
	{
		IdleBlinkTimerSec -= DeltaTime;
		if (IdleBlinkTimerSec > 0.0f)
		{
			return;
		}

		bIdleBlinkActive = true;
		IdleBlinkElapsedSec = 0.0f;
	}

	IdleBlinkElapsedSec += DeltaTime;
	const float DurationSec = FMath::Max(0.05f, IdleBlinkDurationSec);
	FTeacherBehaviorEvent IdleBlinkEvent;
	IdleBlinkEvent.EventType = TEXT("idle_blink");
	IdleBlinkEvent.CurveNames = {TEXT("EyeBlinkLeft"), TEXT("EyeBlinkRight")};
	IdleBlinkEvent.StartSec = 0.0f;
	IdleBlinkEvent.DurationSec = DurationSec;
	IdleBlinkEvent.PeakValue = FMath::Clamp(IdleBlinkPeakAlpha, 0.0f, 1.0f);
	IdleBlinkEvent.AttackSec = DurationSec * 0.4f;
	IdleBlinkEvent.ReleaseSec = DurationSec * 0.6f;
	IdleBlinkEvent.SourceReason = TEXT("idle blink");
	const float LocalAlpha = EvaluateEventAlpha(IdleBlinkEvent, IdleBlinkElapsedSec);

	BlinkAlpha = FMath::Max(BlinkAlpha, LocalAlpha);

	if (IdleBlinkElapsedSec >= DurationSec)
	{
		bIdleBlinkActive = false;
		ScheduleNextIdleBlink();
	}
}

void UTeacherBehaviorPlayerComponent::ScheduleNextIdleBlink()
{
	const float MinSec = FMath::Max(0.5f, IdleBlinkIntervalMinSec);
	const float MaxSec = FMath::Max(MinSec, IdleBlinkIntervalMaxSec);
	IdleBlinkTimerSec = FMath::FRandRange(MinSec, MaxSec);
	IdleBlinkElapsedSec = 0.0f;
}

void UTeacherBehaviorPlayerComponent::ApplyEventAlpha(const FTeacherBehaviorEvent& Event, float Alpha)
{
	if (EventDrivesBlink(Event))
	{
		BlinkAlpha = FMath::Max(BlinkAlpha, Alpha);
	}

	if (EventDrivesSmile(Event))
	{
		SmileAlpha = FMath::Max(SmileAlpha, Alpha);
	}

	if (EventDrivesBrow(Event))
	{
		BrowAlpha = FMath::Max(BrowAlpha, Alpha);
	}

	for (const FString& CurveNameText : Event.CurveNames)
	{
		if (CurveNameText.IsEmpty())
		{
			continue;
		}

		const FName CurveName(*CurveNameText);
		KnownModifyCurveNames.Add(CurveName);
		float& CurrentValue = ActiveModifyCurveValues.FindOrAdd(CurveName);
		CurrentValue = FMath::Max(CurrentValue, Alpha);
	}
}

bool UTeacherBehaviorPlayerComponent::EventDrivesBlink(const FTeacherBehaviorEvent& Event) const
{
	if (Event.EventType.Contains(TEXT("blink"), ESearchCase::IgnoreCase))
	{
		return true;
	}

	for (const FString& CurveName : Event.CurveNames)
	{
		if (CurveName.Contains(TEXT("EyeBlinkLeft"), ESearchCase::IgnoreCase) || CurveName.Contains(TEXT("EyeBlinkRight"), ESearchCase::IgnoreCase))
		{
			return true;
		}
	}

	return false;
}

bool UTeacherBehaviorPlayerComponent::EventDrivesSmile(const FTeacherBehaviorEvent& Event) const
{
	if (Event.EventType.Contains(TEXT("smile"), ESearchCase::IgnoreCase))
	{
		return true;
	}

	for (const FString& CurveName : Event.CurveNames)
	{
		if (CurveName.Contains(TEXT("MouthSmileLeft"), ESearchCase::IgnoreCase) || CurveName.Contains(TEXT("MouthSmileRight"), ESearchCase::IgnoreCase))
		{
			return true;
		}
	}

	return false;
}

bool UTeacherBehaviorPlayerComponent::EventDrivesBrow(const FTeacherBehaviorEvent& Event) const
{
	if (Event.EventType.Contains(TEXT("brow"), ESearchCase::IgnoreCase) || Event.EventType.Contains(TEXT("brow_raise"), ESearchCase::IgnoreCase))
	{
		return true;
	}

	for (const FString& CurveName : Event.CurveNames)
	{
		if (
			CurveName.Contains(TEXT("BrowInnerUp"), ESearchCase::IgnoreCase) ||
			CurveName.Contains(TEXT("BrowDownLeft"), ESearchCase::IgnoreCase) ||
			CurveName.Contains(TEXT("BrowDownRight"), ESearchCase::IgnoreCase)
		)
		{
			return true;
		}
	}

	return false;
}

float UTeacherBehaviorPlayerComponent::SmoothStep01(float Value)
{
	const float X = FMath::Clamp(Value, 0.0f, 1.0f);
	return X * X * (3.0f - 2.0f * X);
}
