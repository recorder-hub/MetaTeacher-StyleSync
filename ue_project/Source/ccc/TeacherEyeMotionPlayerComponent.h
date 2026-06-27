#pragma once

#include "CoreMinimal.h"
#include "Components/ActorComponent.h"
#include "TeacherEyeMotionPlayerComponent.generated.h"

class USkeletalMeshComponent;
class UAnimInstance;
class FNumericProperty;

USTRUCT(BlueprintType)
struct FTeacherEyeMotionFrame
{
	GENERATED_BODY()

	UPROPERTY(BlueprintReadOnly, Category = "Teacher Eye Motion")
	float TimeSec = 0.0f;

	UPROPERTY(BlueprintReadOnly, Category = "Teacher Eye Motion")
	float LeftEyeYawDeg = 0.0f;

	UPROPERTY(BlueprintReadOnly, Category = "Teacher Eye Motion")
	float LeftEyePitchDeg = 0.0f;

	UPROPERTY(BlueprintReadOnly, Category = "Teacher Eye Motion")
	float LeftEyeRollDeg = 0.0f;

	UPROPERTY(BlueprintReadOnly, Category = "Teacher Eye Motion")
	float RightEyeYawDeg = 0.0f;

	UPROPERTY(BlueprintReadOnly, Category = "Teacher Eye Motion")
	float RightEyePitchDeg = 0.0f;

	UPROPERTY(BlueprintReadOnly, Category = "Teacher Eye Motion")
	float RightEyeRollDeg = 0.0f;

	UPROPERTY(BlueprintReadOnly, Category = "Teacher Eye Motion")
	float HeadYawDeg = 0.0f;

	UPROPERTY(BlueprintReadOnly, Category = "Teacher Eye Motion")
	float HeadPitchDeg = 0.0f;

	UPROPERTY(BlueprintReadOnly, Category = "Teacher Eye Motion")
	float HeadRollDeg = 0.0f;
};

UCLASS(ClassGroup = (Custom), meta = (BlueprintSpawnableComponent))
class CCC_API UTeacherEyeMotionPlayerComponent : public UActorComponent
{
	GENERATED_BODY()

public:
	UTeacherEyeMotionPlayerComponent();

	virtual void TickComponent(float DeltaTime, ELevelTick TickType, FActorComponentTickFunction* ThisTickFunction) override;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Teacher Eye Motion|Auto Load")
	FString DefaultEyeMotionPath = TEXT("D:/ue_proj/ccc/Saved/MetaTeacher/eye_motion_curves_express4d_teacher_calm.json");

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Teacher Eye Motion|Auto Load")
	bool bAutoLoadDefaultOnBeginPlay = true;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Teacher Eye Motion|Auto Load")
	bool bAutoStartOnBeginPlay = true;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Teacher Eye Motion|Playback")
	bool bLoopPlayback = true;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Teacher Eye Motion|PostProcess AnimBP")
	bool bDrivePostProcessAnimInstanceVariables = true;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Teacher Eye Motion|PostProcess AnimBP")
	bool bFallbackToMainAnimInstance = false;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Teacher Eye Motion|PostProcess AnimBP")
	FString FaceComponentName = TEXT("Face");

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Teacher Eye Motion|PostProcess AnimBP")
	FName EyeYawVariableName = TEXT("EyeYawDeg");

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Teacher Eye Motion|PostProcess AnimBP")
	FName EyePitchVariableName = TEXT("EyePitchDeg");

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Teacher Eye Motion|PostProcess AnimBP")
	FName EyeRollVariableName = TEXT("EyeRollDeg");

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Teacher Eye Motion|Tuning")
	float EyeYawMultiplier = 1.0f;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Teacher Eye Motion|Tuning")
	float EyePitchMultiplier = 1.0f;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Teacher Eye Motion|Tuning")
	float EyeRollMultiplier = 1.0f;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Teacher Eye Motion|Tuning")
	float EyeYawOffsetDeg = 0.0f;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Teacher Eye Motion|Tuning")
	float EyePitchOffsetDeg = 0.0f;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Teacher Eye Motion|Tuning")
	float EyeRollOffsetDeg = 0.0f;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Teacher Eye Motion|Debug")
	bool bShowDebugMessages = false;

	UFUNCTION(BlueprintCallable, Category = "Teacher Eye Motion")
	bool LoadEyeMotionCurvesFromFile(const FString& FilePath);

	UFUNCTION(BlueprintCallable, Category = "Teacher Eye Motion")
	void StartEyeMotion();

	UFUNCTION(BlueprintCallable, Category = "Teacher Eye Motion")
	void StopEyeMotion();

	UFUNCTION(BlueprintCallable, Category = "Teacher Eye Motion")
	void ResetEyeMotion();

	UFUNCTION(BlueprintPure, Category = "Teacher Eye Motion")
	bool IsEyeMotionPlaying() const;

	UFUNCTION(BlueprintPure, Category = "Teacher Eye Motion")
	float GetPlaybackTimeSec() const;

	UFUNCTION(BlueprintPure, Category = "Teacher Eye Motion")
	float GetDurationSec() const;

	UFUNCTION(BlueprintPure, Category = "Teacher Eye Motion")
	int32 GetLoadedFrameCount() const;

	UFUNCTION(BlueprintPure, Category = "Teacher Eye Motion")
	float GetEyeYawDeg() const;

	UFUNCTION(BlueprintPure, Category = "Teacher Eye Motion")
	float GetEyePitchDeg() const;

	UFUNCTION(BlueprintPure, Category = "Teacher Eye Motion")
	float GetEyeRollDeg() const;

	UFUNCTION(BlueprintPure, Category = "Teacher Eye Motion")
	TArray<FString> GetWarnings() const;

protected:
	virtual void BeginPlay() override;

private:
	UPROPERTY()
	TArray<FTeacherEyeMotionFrame> Frames;

	UPROPERTY()
	TArray<FString> Warnings;

	UPROPERTY(Transient)
	TWeakObjectPtr<USkeletalMeshComponent> CachedFaceComponent;

	float Fps = 60.0f;
	float DurationSec = 0.0f;
	float PlaybackTimeSec = 0.0f;
	bool bIsPlaying = false;

	float CurrentEyeYawDeg = 0.0f;
	float CurrentEyePitchDeg = 0.0f;
	float CurrentEyeRollDeg = 0.0f;
	float LastDebugMessageTime = -1000.0f;

	void EvaluateAtTime(float TimeSec);
	FTeacherEyeMotionFrame InterpolateFrames(const FTeacherEyeMotionFrame& A, const FTeacherEyeMotionFrame& B, float Alpha) const;
	void DrivePostProcessAnimInstanceVariables();
	USkeletalMeshComponent* FindOwnerFaceComponent() const;
	UAnimInstance* GetTargetAnimInstance(USkeletalMeshComponent* FaceComponent) const;
	bool SetAnimInstanceFloatVariable(UAnimInstance* AnimInstance, const FName& VariableName, float Value) const;
	FNumericProperty* FindLooseFloatProperty(UAnimInstance* AnimInstance, const FName& VariableName) const;
	static FString NormalizeVariableName(const FString& Name);
	static float ReadJsonFloat(const TSharedPtr<class FJsonObject>& Object, const TCHAR* FieldName, float DefaultValue);
	void ShowDebugMessage(const FString& Message, const FColor& Color);
};
