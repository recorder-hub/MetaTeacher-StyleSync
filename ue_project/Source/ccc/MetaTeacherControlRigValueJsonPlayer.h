#pragma once

#include "CoreMinimal.h"
#include "GameFramework/Actor.h"
#include "MetaTeacherControlRigValueJsonPlayer.generated.h"

class UControlRigComponent;

UENUM(BlueprintType)
enum class EMetaTeacherControlRigValueType : uint8
{
	Float,
	Vector2D
};

USTRUCT(BlueprintType)
struct FMetaTeacherControlRigValueSpec
{
	GENERATED_BODY()

	UPROPERTY(BlueprintReadOnly, Category = "MetaTeacher ControlRig")
	FName ControlName;

	UPROPERTY(BlueprintReadOnly, Category = "MetaTeacher ControlRig")
	EMetaTeacherControlRigValueType ValueType = EMetaTeacherControlRigValueType::Float;
};

USTRUCT(BlueprintType)
struct FMetaTeacherControlRigValueFrame
{
	GENERATED_BODY()

	UPROPERTY(BlueprintReadOnly, Category = "MetaTeacher ControlRig")
	TArray<float> Values;
};

USTRUCT(BlueprintType)
struct FMetaTeacherControlRigValueSegment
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
class CCC_API AMetaTeacherControlRigValueJsonPlayer : public AActor
{
	GENERATED_BODY()

public:
	AMetaTeacherControlRigValueJsonPlayer();

	virtual void BeginPlay() override;
	virtual void Tick(float DeltaSeconds) override;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "MetaTeacher ControlRig")
	FString JsonPath = TEXT("D:/ue_proj/ccc/Saved/MetaTeacher/controlrig_value_probe.json");

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "MetaTeacher ControlRig")
	FString TargetActorNameContains = TEXT("BP_teacher");

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "MetaTeacher ControlRig")
	FName ControlRigComponentName = TEXT("FaceRuntimeControlRig");

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "MetaTeacher ControlRig")
	bool bAutoLoadAndPlayOnBeginPlay = true;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "MetaTeacher ControlRig")
	bool bLoop = true;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "MetaTeacher ControlRig")
	bool bShowDebugMessages = true;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "MetaTeacher ControlRig", meta = (ClampMin = "0.0", ClampMax = "20.0"))
	float GlobalValueScale = 1.0f;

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
	TArray<FMetaTeacherControlRigValueSpec> Specs;

	UPROPERTY()
	TArray<FMetaTeacherControlRigValueFrame> Frames;

	UPROPERTY()
	TArray<FMetaTeacherControlRigValueSegment> Segments;

	float FPS = 60.0f;
	float DurationSec = 0.0f;
	float PlaybackTimeSec = 0.0f;
	bool bPlaying = false;
	int32 LastAppliedFrame = INDEX_NONE;
	FString LastSegmentLabel;

	UControlRigComponent* ResolveControlRigComponent();
	void ShowDebugMessage(const FString& Message, const FColor& Color = FColor::Green) const;
	FString SegmentLabelForFrame(int32 FrameIndex) const;
};
