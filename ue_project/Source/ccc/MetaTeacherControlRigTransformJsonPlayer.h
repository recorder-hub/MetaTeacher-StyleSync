#pragma once

#include "CoreMinimal.h"
#include "GameFramework/Actor.h"
#include "MetaTeacherControlRigTransformJsonPlayer.generated.h"

class UControlRigComponent;

USTRUCT(BlueprintType)
struct FMetaTeacherControlRigTransformCommand
{
	GENERATED_BODY()

	UPROPERTY(BlueprintReadOnly, Category = "MetaTeacher ControlRig")
	FName ControlName;

	UPROPERTY(BlueprintReadOnly, Category = "MetaTeacher ControlRig")
	FVector Location = FVector::ZeroVector;

	UPROPERTY(BlueprintReadOnly, Category = "MetaTeacher ControlRig")
	FRotator Rotation = FRotator::ZeroRotator;

	UPROPERTY(BlueprintReadOnly, Category = "MetaTeacher ControlRig")
	FVector Scale = FVector::OneVector;
};

USTRUCT(BlueprintType)
struct FMetaTeacherControlRigTransformFrame
{
	GENERATED_BODY()

	UPROPERTY(BlueprintReadOnly, Category = "MetaTeacher ControlRig")
	TArray<FMetaTeacherControlRigTransformCommand> Commands;
};

USTRUCT(BlueprintType)
struct FMetaTeacherControlRigTransformSegment
{
	GENERATED_BODY()

	UPROPERTY(BlueprintReadOnly, Category = "MetaTeacher ControlRig")
	FString Label;

	UPROPERTY(BlueprintReadOnly, Category = "MetaTeacher ControlRig")
	int32 StartFrame = 0;

	UPROPERTY(BlueprintReadOnly, Category = "MetaTeacher ControlRig")
	int32 EndFrame = 0;
};

UCLASS()
class CCC_API AMetaTeacherControlRigTransformJsonPlayer : public AActor
{
	GENERATED_BODY()

public:
	AMetaTeacherControlRigTransformJsonPlayer();

	virtual void BeginPlay() override;
	virtual void Tick(float DeltaSeconds) override;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "MetaTeacher ControlRig")
	FString JsonPath = TEXT("D:/ue_proj/ccc/Saved/MetaTeacher/controlrig_transform_probe.json");

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "MetaTeacher ControlRig")
	FString TargetActorNameContains = TEXT("BP_teacher");

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "MetaTeacher ControlRig")
	FName ControlRigComponentName = TEXT("FaceRuntimeControlRig");

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "MetaTeacher ControlRig")
	bool bAutoLoadAndPlayOnBeginPlay = true;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "MetaTeacher ControlRig")
	bool bLoop = false;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "MetaTeacher ControlRig")
	bool bUseWorldSpace = true;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "MetaTeacher ControlRig")
	bool bShowDebugMessages = true;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "MetaTeacher ControlRig|Smoothing")
	bool bInterpolateFrames = true;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "MetaTeacher ControlRig|Smoothing")
	bool bEnableOutputSmoothing = true;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "MetaTeacher ControlRig|Smoothing", meta = (ClampMin = "1.0", ClampMax = "60.0"))
	float OutputSmoothingSpeed = 18.0f;

	UFUNCTION(BlueprintCallable, Category = "MetaTeacher ControlRig")
	bool LoadJsonFromFile(const FString& FilePath);

	UFUNCTION(BlueprintCallable, Category = "MetaTeacher ControlRig")
	void StartPlayback();

	UFUNCTION(BlueprintCallable, Category = "MetaTeacher ControlRig")
	void StopPlayback();

	UFUNCTION(BlueprintCallable, Category = "MetaTeacher ControlRig")
	void ResetPlayback();

	UFUNCTION(BlueprintCallable, Category = "MetaTeacher ControlRig")
	bool ReloadAndPlay();

	UFUNCTION(BlueprintCallable, Category = "MetaTeacher ControlRig")
	bool ApplyFrameIndex(int32 FrameIndex);

	UFUNCTION(BlueprintPure, Category = "MetaTeacher ControlRig")
	bool IsPlaying() const;

	UFUNCTION(BlueprintPure, Category = "MetaTeacher ControlRig")
	int32 GetLoadedFrameCount() const;

	UFUNCTION(BlueprintPure, Category = "MetaTeacher ControlRig")
	float GetDurationSec() const;

	UFUNCTION(BlueprintPure, Category = "MetaTeacher ControlRig")
	FString GetCurrentSegmentLabel() const;

private:
	UPROPERTY(Transient)
	TWeakObjectPtr<UControlRigComponent> CachedControlRigComponent;

	UPROPERTY()
	TArray<FMetaTeacherControlRigTransformFrame> Frames;

	UPROPERTY()
	TArray<FMetaTeacherControlRigTransformSegment> Segments;

	float FPS = 60.0f;
	float DurationSec = 0.0f;
	float PlaybackTimeSec = 0.0f;
	bool bPlaying = false;
	int32 LastAppliedFrame = INDEX_NONE;
	FString LastSegmentLabel;
	TMap<FName, FTransform> SmoothedControlTransforms;

	UControlRigComponent* ResolveControlRigComponent();
	void ShowDebugMessage(const FString& Message, const FColor& Color = FColor::Green) const;
	bool ParseVector(const TSharedPtr<class FJsonObject>& Object, const TCHAR* FieldName, const FVector& DefaultValue, FVector& OutValue) const;
	bool ParseRotator(const TSharedPtr<class FJsonObject>& Object, const TCHAR* FieldName, const FRotator& DefaultValue, FRotator& OutValue) const;
	FString SegmentLabelForFrame(int32 FrameIndex) const;
	bool ApplyFrameAtTime(float ExactFrameIndex, float DeltaSeconds);
	const FMetaTeacherControlRigTransformCommand* FindCommandInFrame(const FMetaTeacherControlRigTransformFrame& Frame, FName ControlName) const;
};
