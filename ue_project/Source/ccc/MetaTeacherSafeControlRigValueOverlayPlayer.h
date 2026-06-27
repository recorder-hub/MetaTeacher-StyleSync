#pragma once

#include "CoreMinimal.h"
#include "GameFramework/Actor.h"
#include "MetaTeacherSafeControlRigValueOverlayPlayer.generated.h"

class UControlRigComponent;

UENUM(BlueprintType)
enum class EMetaTeacherSafeValueType : uint8
{
	Float,
	Vector2D
};

USTRUCT(BlueprintType)
struct FMetaTeacherSafeValueControl
{
	GENERATED_BODY()

	UPROPERTY(BlueprintReadOnly, Category = "MetaTeacher Safe Value Overlay")
	FName ControlName;

	UPROPERTY(BlueprintReadOnly, Category = "MetaTeacher Safe Value Overlay")
	EMetaTeacherSafeValueType ValueType = EMetaTeacherSafeValueType::Vector2D;

	UPROPERTY(BlueprintReadOnly, Category = "MetaTeacher Safe Value Overlay")
	float FloatValue = 0.0f;

	UPROPERTY(BlueprintReadOnly, Category = "MetaTeacher Safe Value Overlay")
	FVector2D Vector2DValue = FVector2D::ZeroVector;
};

USTRUCT(BlueprintType)
struct FMetaTeacherSafeValueFrame
{
	GENERATED_BODY()

	UPROPERTY(BlueprintReadOnly, Category = "MetaTeacher Safe Value Overlay")
	float TimeSec = 0.0f;

	UPROPERTY(BlueprintReadOnly, Category = "MetaTeacher Safe Value Overlay")
	TArray<FMetaTeacherSafeValueControl> Controls;
};

UCLASS()
class CCC_API AMetaTeacherSafeControlRigValueOverlayPlayer : public AActor
{
	GENERATED_BODY()

public:
	AMetaTeacherSafeControlRigValueOverlayPlayer();

	virtual void BeginPlay() override;
	virtual void Tick(float DeltaSeconds) override;
	virtual void EndPlay(const EEndPlayReason::Type EndPlayReason) override;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "MetaTeacher Safe Value Overlay")
	FString JsonPath = TEXT("D:/ue_proj/ccc/Saved/MetaTeacher/safe_controlrig_value_overlay_plan.json");

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "MetaTeacher Safe Value Overlay")
	FString TargetActorNameContains = TEXT("BP_teacher");

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "MetaTeacher Safe Value Overlay")
	FName ControlRigComponentName = TEXT("FaceRuntimeControlRig");

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "MetaTeacher Safe Value Overlay")
	bool bAutoLoadAndPlayOnBeginPlay = true;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "MetaTeacher Safe Value Overlay")
	bool bLoop = true;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "MetaTeacher Safe Value Overlay")
	bool bResetToZeroWhenStop = true;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "MetaTeacher Safe Value Overlay")
	bool bBlockMouthAndJawControls = true;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "MetaTeacher Safe Value Overlay")
	bool bShowDebugMessages = true;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "MetaTeacher Safe Value Overlay", meta = (ClampMin = "0.0", ClampMax = "50.0"))
	float GlobalValueScale = 1.0f;

	UFUNCTION(BlueprintCallable, Category = "MetaTeacher Safe Value Overlay")
	bool LoadPlanFromFile(const FString& FilePath);

	UFUNCTION(BlueprintCallable, Category = "MetaTeacher Safe Value Overlay")
	bool ReloadAndPlay();

	UFUNCTION(BlueprintCallable, Category = "MetaTeacher Safe Value Overlay")
	bool StartPlayback();

	UFUNCTION(BlueprintCallable, Category = "MetaTeacher Safe Value Overlay")
	void StopAndReset();

	UFUNCTION(BlueprintCallable, Category = "MetaTeacher Safe Value Overlay")
	void ResetControlsToZero();

	UFUNCTION(BlueprintCallable, Category = "MetaTeacher Safe Value Overlay")
	bool ApplyAtTime(float TimeSec);

	UFUNCTION(BlueprintPure, Category = "MetaTeacher Safe Value Overlay")
	bool IsPlaying() const;

	UFUNCTION(BlueprintPure, Category = "MetaTeacher Safe Value Overlay")
	int32 GetLoadedFrameCount() const;

	UFUNCTION(BlueprintPure, Category = "MetaTeacher Safe Value Overlay")
	float GetDurationSec() const;

private:
	UPROPERTY(Transient)
	TWeakObjectPtr<UControlRigComponent> CachedControlRigComponent;

	UPROPERTY()
	TArray<FMetaTeacherSafeValueFrame> Frames;

	TSet<FName> RequiredControlNames;
	TMap<FName, EMetaTeacherSafeValueType> ControlTypes;
	TArray<FName> OrderedControlNames;
	TArray<EMetaTeacherSafeValueType> OrderedControlTypes;

	float FPS = 60.0f;
	float DurationSec = 0.0f;
	float PlaybackTimeSec = 0.0f;
	bool bPlaying = false;
	int32 LastFramePairIndex = 0;

	UControlRigComponent* ResolveControlRigComponent();
	void BuildIndexedControlCache();
	bool IsBlockedControlName(const FName& ControlName) const;
	bool FindFramePair(float TimeSec, int32& OutA, int32& OutB, float& OutAlpha);
	void ShowDebugMessage(const FString& Message, const FColor& Color = FColor::Green) const;
};
