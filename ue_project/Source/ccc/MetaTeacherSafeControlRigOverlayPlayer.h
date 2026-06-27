#pragma once

#include "CoreMinimal.h"
#include "GameFramework/Actor.h"
#include "MetaTeacherSafeControlRigOverlayPlayer.generated.h"

class UControlRigComponent;

USTRUCT(BlueprintType)
struct FMetaTeacherSafeControlOffset
{
	GENERATED_BODY()

	UPROPERTY(BlueprintReadOnly, Category = "MetaTeacher Safe Overlay")
	FName ControlName;

	UPROPERTY(BlueprintReadOnly, Category = "MetaTeacher Safe Overlay")
	FVector LocationOffset = FVector::ZeroVector;

	UPROPERTY(BlueprintReadOnly, Category = "MetaTeacher Safe Overlay")
	FRotator RotationOffset = FRotator::ZeroRotator;

	UPROPERTY(BlueprintReadOnly, Category = "MetaTeacher Safe Overlay")
	float Weight = 1.0f;
};

USTRUCT(BlueprintType)
struct FMetaTeacherSafeOverlayFrame
{
	GENERATED_BODY()

	UPROPERTY(BlueprintReadOnly, Category = "MetaTeacher Safe Overlay")
	float TimeSec = 0.0f;

	UPROPERTY(BlueprintReadOnly, Category = "MetaTeacher Safe Overlay")
	TArray<FMetaTeacherSafeControlOffset> Offsets;
};

UCLASS()
class CCC_API AMetaTeacherSafeControlRigOverlayPlayer : public AActor
{
	GENERATED_BODY()

public:
	AMetaTeacherSafeControlRigOverlayPlayer();

	virtual void BeginPlay() override;
	virtual void Tick(float DeltaSeconds) override;
	virtual void EndPlay(const EEndPlayReason::Type EndPlayReason) override;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "MetaTeacher Safe Overlay")
	FString JsonPath = TEXT("D:/ue_proj/ccc/Saved/MetaTeacher/safe_controlrig_overlay_plan.json");

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "MetaTeacher Safe Overlay")
	FString TargetActorNameContains = TEXT("BP_teacher");

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "MetaTeacher Safe Overlay")
	FName ControlRigComponentName = TEXT("FaceRuntimeControlRig");

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "MetaTeacher Safe Overlay")
	bool bAutoLoadAndPlayOnBeginPlay = true;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "MetaTeacher Safe Overlay")
	bool bLoop = true;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "MetaTeacher Safe Overlay")
	bool bRestoreBaseWhenStop = true;

	// 默认保护嘴和 jaw，防止再次把嘴拉歪。需要嘴部时再手动关掉。
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "MetaTeacher Safe Overlay")
	bool bBlockMouthAndJawControls = true;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "MetaTeacher Safe Overlay")
	bool bShowDebugMessages = true;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "MetaTeacher Safe Overlay", meta = (ClampMin = "0.0", ClampMax = "20.0"))
	float GlobalLocationScale = 1.0f;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "MetaTeacher Safe Overlay", meta = (ClampMin = "0.0", ClampMax = "20.0"))
	float GlobalRotationScale = 1.0f;

	UFUNCTION(BlueprintCallable, Category = "MetaTeacher Safe Overlay")
	bool LoadPlanFromFile(const FString& FilePath);

	UFUNCTION(BlueprintCallable, Category = "MetaTeacher Safe Overlay")
	bool ReloadAndPlay();

	UFUNCTION(BlueprintCallable, Category = "MetaTeacher Safe Overlay")
	bool StartPlayback();

	UFUNCTION(BlueprintCallable, Category = "MetaTeacher Safe Overlay")
	void StopAndRestore();

	UFUNCTION(BlueprintCallable, Category = "MetaTeacher Safe Overlay")
	void RestoreBasePose();

	UFUNCTION(BlueprintCallable, Category = "MetaTeacher Safe Overlay")
	bool RecacheBasePose();

	UFUNCTION(BlueprintCallable, Category = "MetaTeacher Safe Overlay")
	bool ApplyAtTime(float TimeSec);

	UFUNCTION(BlueprintPure, Category = "MetaTeacher Safe Overlay")
	bool IsPlaying() const;

	UFUNCTION(BlueprintPure, Category = "MetaTeacher Safe Overlay")
	int32 GetLoadedFrameCount() const;

	UFUNCTION(BlueprintPure, Category = "MetaTeacher Safe Overlay")
	float GetDurationSec() const;

private:
	UPROPERTY(Transient)
	TWeakObjectPtr<UControlRigComponent> CachedControlRigComponent;

	UPROPERTY()
	TArray<FMetaTeacherSafeOverlayFrame> Frames;

	UPROPERTY()
	TMap<FName, FTransform> BaseTransforms;

	TSet<FName> RequiredControlNames;

	float FPS = 60.0f;
	float DurationSec = 0.0f;
	float PlaybackTimeSec = 0.0f;
	bool bPlaying = false;
	bool bBaseCached = false;

	UControlRigComponent* ResolveControlRigComponent();
	bool IsBlockedControlName(const FName& ControlName) const;
	bool FindOffsetInFrame(const FMetaTeacherSafeOverlayFrame& Frame, const FName& ControlName, FMetaTeacherSafeControlOffset& OutOffset) const;
	bool FindFramePair(float TimeSec, int32& OutA, int32& OutB, float& OutAlpha) const;
	void ShowDebugMessage(const FString& Message, const FColor& Color = FColor::Green) const;
};
