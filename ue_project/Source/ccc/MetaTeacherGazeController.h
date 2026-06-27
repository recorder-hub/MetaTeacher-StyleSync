#pragma once

#include "CoreMinimal.h"
#include "GameFramework/Actor.h"
#include "MetaTeacherGazeController.generated.h"

class USkeletalMeshComponent;
class UControlRig;
struct FAnimNode_ModifyCurve;

struct FMetaTeacherHeadMotionEvent
{
	FString EventType;
	float StartSec = 0.0f;
	float DurationSec = 0.0f;
	float Strength = 1.0f;
	float YawDeg = 0.0f;
	float PitchDeg = 0.0f;
	float RollDeg = 0.0f;
	float AttackSec = 0.12f;
	float ReleaseSec = 0.18f;
};

UCLASS(Blueprintable)
class CCC_API AMetaTeacherGazeController : public AActor
{
	GENERATED_BODY()

public:
	AMetaTeacherGazeController();

	virtual void BeginPlay() override;
	virtual void Tick(float DeltaSeconds) override;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "MetaTeacher|Gaze")
	FString TargetActorNameContains = TEXT("BP_teacher");

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "MetaTeacher|Gaze")
	FString FaceComponentName = TEXT("Face");

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "MetaTeacher|Gaze")
	FString BodyComponentName = TEXT("Body");

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "MetaTeacher|Gaze")
	FString CameraActorNameContains = TEXT("MetaTeacher_EyeContactCamera");

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "MetaTeacher|Gaze")
	bool bUsePlayerCameraFirst = false;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "MetaTeacher|Gaze")
	FName LeftEyeBoneName = TEXT("FACIAL_L_Eye");

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "MetaTeacher|Gaze")
	FName RightEyeBoneName = TEXT("FACIAL_R_Eye");

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "MetaTeacher|Gaze")
	bool bDriveEyeMorphTargets = false;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "MetaTeacher|Gaze")
	bool bDriveModifyCurveNode = false;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "MetaTeacher|Gaze")
	bool bDriveAnimInstanceVariables = false;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "MetaTeacher|Gaze")
	bool bDriveEyeBoneVariables = false;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "MetaTeacher|Gaze")
	bool bForceEyeBoneMode = true;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "MetaTeacher|Gaze")
	bool bDebugForceEyePulse = false;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "MetaTeacher|Gaze")
	bool bShowDebugMessages = false;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "MetaTeacher|Gaze")
	bool bDisableDuplicateControllersForSameTarget = true;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "MetaTeacher|Gaze")
	bool bDriveFaceComponentRotation = false;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "MetaTeacher|Gaze")
	bool bDriveActorYawTowardViewer = false;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "MetaTeacher|Gaze")
	bool bDriveVerticalEyeCurves = false;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "MetaTeacher|Head")
	bool bDriveBodyAnimInstanceHeadVariables = true;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "MetaTeacher|Gaze", meta = (ClampMin = "0.0", ClampMax = "1.0"))
	float GazeStrength = 1.0f;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "MetaTeacher|Gaze", meta = (ClampMin = "0.0", ClampMax = "1.0"))
	float EyeLookDownBias = 0.0f;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "MetaTeacher|Gaze", meta = (ClampMin = "0.0", ClampMax = "1.0"))
	float EyeLookUpBias = 0.0f;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "MetaTeacher|Gaze", meta = (ClampMin = "0.0", ClampMax = "1.0"))
	float EyeConvergence = 0.018f;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "MetaTeacher|Gaze", meta = (ClampMin = "0.0", ClampMax = "1.0"))
	float MicroSaccadeAmount = 0.012f;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "MetaTeacher|Gaze", meta = (ClampMin = "0.0", ClampMax = "1.0"))
	float NeutralEyeRelaxAmount = 0.10f;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "MetaTeacher|Gaze")
	bool bCalibrateCurrentViewAsNeutral = true;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "MetaTeacher|Gaze", meta = (ClampMin = "0.0", ClampMax = "10.0"))
	float NeutralDeadZoneDeg = 1.0f;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "MetaTeacher|Gaze", meta = (ClampMin = "0.1", ClampMax = "10.0"))
	float MicroSaccadeIntervalMin = 1.8f;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "MetaTeacher|Gaze", meta = (ClampMin = "0.1", ClampMax = "10.0"))
	float MicroSaccadeIntervalMax = 4.0f;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "MetaTeacher|Gaze", meta = (ClampMin = "-20.0", ClampMax = "20.0"))
	float HeadPitchBiasDeg = 0.0f;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "MetaTeacher|Gaze")
	bool bAddProceduralHeadMotion = false;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "MetaTeacher|Gaze", meta = (ClampMin = "0.0", ClampMax = "20.0"))
	float HeadIdleYawDeg = 2.0f;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "MetaTeacher|Gaze", meta = (ClampMin = "0.0", ClampMax = "20.0"))
	float HeadIdlePitchDeg = 1.2f;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "MetaTeacher|Gaze", meta = (ClampMin = "0.0", ClampMax = "10.0"))
	float HeadIdleRollDeg = 0.4f;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "MetaTeacher|Gaze", meta = (ClampMin = "0.0", ClampMax = "5.0"))
	float HeadIdleSpeed = 0.65f;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "MetaTeacher|Head", meta = (ClampMin = "0.0", ClampMax = "20.0"))
	float BodyHeadYawAmplitudeDeg = 4.0f;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "MetaTeacher|Head")
	bool bSuppressHeadYawDuringSpeechPlan = false;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "MetaTeacher|Head", meta = (ClampMin = "0.0", ClampMax = "20.0"))
	float BodyHeadPitchAmplitudeDeg = 1.0f;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "MetaTeacher|Head", meta = (ClampMin = "-30.0", ClampMax = "30.0"))
	float BodyHeadPitchBiasDeg = 0.0f;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "MetaTeacher|Head", meta = (ClampMin = "0.0", ClampMax = "20.0"))
	float BodyHeadRollAmplitudeDeg = 0.4f;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "MetaTeacher|Head", meta = (ClampMin = "0.0", ClampMax = "5.0"))
	float BodyHeadMotionSpeed = 0.75f;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "MetaTeacher|Breathing")
	bool bDriveBodyAnimInstanceBreathing = true;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "MetaTeacher|Breathing", meta = (ClampMin = "1.0", ClampMax = "12.0"))
	float BreathCycleSec = 4.6f;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "MetaTeacher|Breathing", meta = (ClampMin = "0.0", ClampMax = "5.0"))
	float BreathChestLiftCm = 0.45f;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "MetaTeacher|Breathing", meta = (ClampMin = "0.0", ClampMax = "5.0"))
	float BreathChestPitchDeg = 0.8f;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "MetaTeacher|Head Plan")
	bool bUseHeadMotionPlan = true;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "MetaTeacher|Head Plan")
	FString HeadMotionPlanPath = TEXT("D:/ue_proj/ccc/Saved/MetaTeacher/head_motion_plan.json");

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "MetaTeacher|Head Plan")
	bool bAutoReloadHeadMotionPlanOnFileChange = true;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "MetaTeacher|Head Plan", meta = (ClampMin = "0.05", ClampMax = "5.0"))
	float HeadMotionPlanFilePollIntervalSec = 0.2f;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "MetaTeacher|Head Plan")
	bool bLoopHeadMotionPlan = false;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "MetaTeacher|Head Plan", meta = (ClampMin = "0.0", ClampMax = "1.0"))
	float HeadMotionPlanBlend = 1.0f;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "MetaTeacher|Head Plan", meta = (ClampMin = "0.0", ClampMax = "1.0"))
	float IdleHeadMotionScaleWhenPlanLoaded = 0.0f;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "MetaTeacher|Gaze", meta = (ClampMin = "0.0", ClampMax = "30.0"))
	float MaxHeadYawDeg = 8.0f;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "MetaTeacher|Gaze", meta = (ClampMin = "0.0", ClampMax = "30.0"))
	float MaxHeadPitchDeg = 6.0f;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "MetaTeacher|Gaze", meta = (ClampMin = "0.0", ClampMax = "30.0"))
	float MaxActorYawDeg = 8.0f;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "MetaTeacher|Gaze", meta = (ClampMin = "0.0", ClampMax = "30.0"))
	float MaxEyeYawAmount = 0.12f;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "MetaTeacher|Gaze", meta = (ClampMin = "0.0", ClampMax = "30.0"))
	float MaxEyePitchAmount = 0.08f;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "MetaTeacher|Gaze", meta = (ClampMin = "0.0", ClampMax = "45.0"))
	float MaxEyeBoneYawDeg = 12.0f;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "MetaTeacher|Gaze", meta = (ClampMin = "0.0", ClampMax = "45.0"))
	float MaxEyeBonePitchDeg = 10.0f;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "MetaTeacher|Gaze", meta = (ClampMin = "-20.0", ClampMax = "20.0"))
	float EyeBonePitchBiasDeg = -6.0f;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "MetaTeacher|Gaze", meta = (ClampMin = "0.0", ClampMax = "5.0"))
	float EyeBoneMicroSaccadeYawDeg = 1.2f;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "MetaTeacher|Gaze", meta = (ClampMin = "0.0", ClampMax = "5.0"))
	float EyeBoneMicroSaccadePitchDeg = 0.7f;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "MetaTeacher|Gaze", meta = (ClampMin = "0.1", ClampMax = "30.0"))
	float InterpSpeed = 6.0f;

	UFUNCTION(BlueprintPure, Category = "MetaTeacher|Gaze")
	bool HasGazeTarget() const;

	UFUNCTION(BlueprintPure, Category = "MetaTeacher|Gaze")
	float GetCurrentEyeLookDown() const;

	UFUNCTION(BlueprintPure, Category = "MetaTeacher|Gaze")
	FRotator GetCurrentHeadOffset() const;

	UFUNCTION(BlueprintCallable, Category = "MetaTeacher|Head Plan")
	bool ReloadHeadMotionPlanAndRestart();

private:
	UPROPERTY(Transient)
	TWeakObjectPtr<AActor> CachedTargetActor;

	UPROPERTY(Transient)
	TWeakObjectPtr<USkeletalMeshComponent> CachedFaceComponent;

	UPROPERTY(Transient)
	TWeakObjectPtr<USkeletalMeshComponent> CachedBodyComponent;

	FRotator InitialFaceRelativeRotation = FRotator::ZeroRotator;
	FRotator InitialActorRotation = FRotator::ZeroRotator;
	FRotator CurrentHeadOffset = FRotator::ZeroRotator;
	bool bHasNeutralGaze = false;
	float NeutralLocalYawDeg = 0.0f;
	float NeutralLocalPitchDeg = 0.0f;
	float CurrentActorYawOffset = 0.0f;
	float CurrentEyeLookDown = 0.0f;
	float CurrentEyeLookUp = 0.0f;
	float CurrentEyeLookLeft = 0.0f;
	float CurrentEyeLookRight = 0.0f;
	float CurrentEyeYawDeg = 0.0f;
	float CurrentEyePitchDeg = 0.0f;
	float CurrentSaccadeX = 0.0f;
	float CurrentSaccadeY = 0.0f;
	float TargetSaccadeX = 0.0f;
	float TargetSaccadeY = 0.0f;
	float TimeToNextSaccade = 0.0f;
	float PlaybackTime = 0.0f;
	float HeadMotionPlaybackTime = 0.0f;
	float HeadMotionPlanDurationSec = 0.0f;
	float LastDebugMessageTime = -1000.0f;
	FDateTime LastHeadMotionPlanTimestamp = FDateTime::MinValue();
	float TimeUntilNextHeadMotionPlanPollSec = 0.0f;
	bool bHeadMotionPlanLoaded = false;
	bool bDisabledAsDuplicate = false;
	bool bRuntimeProbeWritten = false;
	bool bFaceTickPrerequisiteAdded = false;
	TArray<FMetaTeacherHeadMotionEvent> HeadMotionEvents;

	AActor* FindTargetActor() const;
	USkeletalMeshComponent* FindFaceComponent(AActor* TargetActor) const;
	USkeletalMeshComponent* FindNamedSkeletalMeshComponent(AActor* TargetActor, const FString& ComponentNameHint) const;
	bool GetViewerLocation(FVector& OutLocation) const;
	void ConfigureFaceComponentForRuntimeDrive();
	void UpdateGaze(float DeltaSeconds);
	void UpdateBodyHeadVariables();
	void UpdateBodyBreathingVariables();
	void LoadHeadMotionPlan();
	void PollHeadMotionPlanFileChange(float DeltaSeconds);
	bool GetHeadMotionPlanFileTimestamp(FDateTime& OutTimestamp) const;
	void EvaluateHeadMotionPlan(float& OutYawDeg, float& OutPitchDeg, float& OutRollDeg) const;
	float EvaluateHeadMotionEventAlpha(const FMetaTeacherHeadMotionEvent& Event, float TimeSec) const;
	void UpdateMicroSaccade(float DeltaSeconds);
	void ApplyEyeModifyCurves();
	void UpdateEyeBoneVariables();
	bool GetEyeOrigin(FVector& OutEyeOrigin) const;
	bool SetModifyCurveValue(const FName& CurveName, float Value, bool bClampToUnitRange = true);
	FAnimNode_ModifyCurve* FindModifyCurveNode() const;
	bool SetPostProcessControlRigFloat(const FName& ControlName, float Value, bool bClampToUnitRange = true);
	bool SetPostProcessControlRigRotator(const FName& ControlName, const FRotator& Rotator);
	bool SetAnimInstanceFloatVariable(const FName& VariableName, float Value, bool bClampToUnitRange = true);
	bool SetAnimInstanceFloatVariable(USkeletalMeshComponent* MeshComponent, const FName& VariableName, float Value, bool bClampToUnitRange = true) const;
	void ShowDebugMessage(const FString& Message, const FColor& Color = FColor::Yellow);
	void WriteRuntimeProbe();
	void AppendPostProcessControlRigProbe(TArray<FString>& Lines) const;
	void ApplyEyeMorphTargets();
	void ApplyNeutralEyeRelax();
	void ApplyMorphTargetVariants(const TArray<FName>& Names, float Value);
	float ApplyNeutralDeadZone(float Value) const;
};
