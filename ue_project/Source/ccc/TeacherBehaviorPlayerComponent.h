#pragma once

#include "CoreMinimal.h"
#include "Components/ActorComponent.h"
#include "TeacherBehaviorPlayerComponent.generated.h"

class USkeletalMeshComponent;
class UAnimInstance;
class FNumericProperty;

USTRUCT(BlueprintType)
struct FTeacherBehaviorEvent
{
	GENERATED_BODY()

	UPROPERTY(BlueprintReadOnly, Category = "Teacher Behavior")
	FString EventType;

	UPROPERTY(BlueprintReadOnly, Category = "Teacher Behavior")
	TArray<FString> CurveNames;

	UPROPERTY(BlueprintReadOnly, Category = "Teacher Behavior")
	float StartSec = 0.0f;

	UPROPERTY(BlueprintReadOnly, Category = "Teacher Behavior")
	float DurationSec = 0.0f;

	UPROPERTY(BlueprintReadOnly, Category = "Teacher Behavior")
	float PeakValue = 1.0f;

	UPROPERTY(BlueprintReadOnly, Category = "Teacher Behavior")
	float AttackSec = 0.0f;

	UPROPERTY(BlueprintReadOnly, Category = "Teacher Behavior")
	float ReleaseSec = 0.0f;

	UPROPERTY(BlueprintReadOnly, Category = "Teacher Behavior")
	FString SourceReason;
};

UCLASS(ClassGroup = (Custom), meta = (BlueprintSpawnableComponent))
class CCC_API UTeacherBehaviorPlayerComponent : public UActorComponent
{
	GENERATED_BODY()

public:
	UTeacherBehaviorPlayerComponent();

	virtual void TickComponent(float DeltaTime, ELevelTick TickType, FActorComponentTickFunction* ThisTickFunction) override;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Teacher Behavior|Auto Load")
	FString DefaultBehaviorPlanPath = TEXT("D:/ue_proj/ccc/Saved/MetaTeacher/teacher_behavior_plan.json");

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Teacher Behavior|Auto Load")
	bool bAutoLoadDefaultPlanOnBeginPlay = true;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Teacher Behavior|Auto Load")
	bool bAutoReloadAndPlayOnPlanFileChange = true;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Teacher Behavior|Auto Load", meta = (ClampMin = "0.05", ClampMax = "5.0"))
	float PlanFilePollIntervalSec = 0.2f;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Teacher Behavior|Face AnimBP")
	bool bDriveFaceAnimInstanceVariables = true;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Teacher Behavior|Face AnimBP")
	bool bDriveModifyCurveNodeValues = true;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Teacher Behavior|Face AnimBP")
	FString FaceComponentName = TEXT("Face");

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Teacher Behavior|Face AnimBP")
	FName BlinkAlphaVariableName = TEXT("BlinkAlpha");

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Teacher Behavior|Face AnimBP")
	FName SmileAlphaVariableName = TEXT("SmileAlpha");

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Teacher Behavior|Face AnimBP")
	FName BrowAlphaVariableName = TEXT("BrowAlpha");

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Teacher Behavior|Face AnimBP", meta = (ClampMin = "0.0", ClampMax = "0.3"))
	float NeutralBlinkAlpha = 0.08f;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Teacher Behavior|Idle Blink")
	bool bEnableIdleBlink = true;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Teacher Behavior|Idle Blink", meta = (ClampMin = "0.5", ClampMax = "20.0"))
	float IdleBlinkIntervalMinSec = 3.0f;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Teacher Behavior|Idle Blink", meta = (ClampMin = "0.5", ClampMax = "20.0"))
	float IdleBlinkIntervalMaxSec = 6.0f;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Teacher Behavior|Idle Blink", meta = (ClampMin = "0.05", ClampMax = "0.5"))
	float IdleBlinkDurationSec = 0.15f;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Teacher Behavior|Idle Blink", meta = (ClampMin = "0.0", ClampMax = "1.0"))
	float IdleBlinkPeakAlpha = 0.75f;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Teacher Behavior|Debug")
	bool bShowDebugMessages = false;

	UFUNCTION(BlueprintCallable, Category = "Teacher Behavior")
	bool LoadBehaviorPlanFromFile(const FString& FilePath);

	UFUNCTION(BlueprintCallable, Category = "Teacher Behavior")
	void StartBehaviorPlan();

	UFUNCTION(BlueprintCallable, Category = "Teacher Behavior")
	void StopBehaviorPlan();

	UFUNCTION(BlueprintCallable, Category = "Teacher Behavior")
	void ResetBehaviorPlan();

	UFUNCTION(BlueprintPure, Category = "Teacher Behavior")
	float GetBlinkAlpha() const;

	UFUNCTION(BlueprintPure, Category = "Teacher Behavior")
	float GetSmileAlpha() const;

	UFUNCTION(BlueprintPure, Category = "Teacher Behavior")
	float GetBrowAlpha() const;

	UFUNCTION(BlueprintPure, Category = "Teacher Behavior")
	bool IsBehaviorPlanPlaying() const;

	UFUNCTION(BlueprintPure, Category = "Teacher Behavior")
	float GetPlaybackTimeSec() const;

	UFUNCTION(BlueprintPure, Category = "Teacher Behavior")
	float GetPlanDurationSec() const;

	UFUNCTION(BlueprintPure, Category = "Teacher Behavior")
	int32 GetLoadedEventCount() const;

	UFUNCTION(BlueprintPure, Category = "Teacher Behavior")
	TArray<FString> GetWarnings() const;

protected:
	virtual void BeginPlay() override;

private:
	UPROPERTY()
	TArray<FTeacherBehaviorEvent> Events;

	UPROPERTY()
	TArray<FString> Warnings;

	UPROPERTY(Transient)
	TWeakObjectPtr<USkeletalMeshComponent> CachedFaceComponent;

	float PlanDurationSec = 0.0f;
	float PlaybackTimeSec = 0.0f;
	bool bIsPlaying = false;
	float BlinkAlpha = 0.0f;
	float SmileAlpha = 0.0f;
	float BrowAlpha = 0.0f;
	TMap<FName, float> ActiveModifyCurveValues;
	TSet<FName> KnownModifyCurveNames;
	FDateTime LastPlanFileTimestamp = FDateTime::MinValue();
	float TimeUntilNextPlanPollSec = 0.0f;
	float LastDebugMessageTime = -1000.0f;
	float IdleBlinkTimerSec = 0.0f;
	float IdleBlinkElapsedSec = 0.0f;
	bool bIdleBlinkActive = false;

	float EvaluateEventAlpha(const FTeacherBehaviorEvent& Event, float TimeSec) const;
	void ClearAlphas();
	void UpdateIdleBlink(float DeltaTime);
	void ScheduleNextIdleBlink();
	void PollDefaultBehaviorPlanFile(float DeltaTime);
	bool GetBehaviorPlanFileTimestamp(const FString& FilePath, FDateTime& OutTimestamp) const;
	USkeletalMeshComponent* FindOwnerFaceComponent() const;
	void DriveFaceAnimInstanceVariables();
	bool DriveModifyCurveNodeValues() const;
	bool SetFaceAnimInstanceFloatVariable(const FName& VariableName, float Value) const;
	bool SetModifyCurveAnimInstanceVariables(const FName& CurveName, float Value) const;
	bool SetModifyCurveNodeValue(const FName& CurveName, float Value) const;
	FNumericProperty* FindLooseFloatProperty(UAnimInstance* AnimInstance, const FName& VariableName) const;
	static FString NormalizeVariableName(const FString& Name);
	void ShowDebugMessage(const FString& Message, const FColor& Color = FColor::Green);
	void ApplyEventAlpha(const FTeacherBehaviorEvent& Event, float Alpha);
	bool EventDrivesBlink(const FTeacherBehaviorEvent& Event) const;
	bool EventDrivesSmile(const FTeacherBehaviorEvent& Event) const;
	bool EventDrivesBrow(const FTeacherBehaviorEvent& Event) const;
	static float SmoothStep01(float Value);
};
