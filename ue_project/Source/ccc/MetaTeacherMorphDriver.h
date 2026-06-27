// Copyright Epic Games, Inc. All Rights Reserved.

#pragma once

#include "CoreMinimal.h"
#include "GameFramework/Actor.h"
#include "MetaTeacherMorphDriver.generated.h"

class USkeletalMeshComponent;

USTRUCT()
struct FMetaTeacherMorphFrame
{
	GENERATED_BODY()

	UPROPERTY()
	float TimeSec = 0.0f;

	UPROPERTY()
	TMap<FName, float> Values;
};

UCLASS()
class CCC_API AMetaTeacherMorphDriver : public AActor
{
	GENERATED_BODY()

public:
	AMetaTeacherMorphDriver();

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "MetaTeacher")
	FString TargetActorLabelPrefix = TEXT("BP_teacher");

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "MetaTeacher")
	FString CsvAbsolutePath = TEXT("D:/ue_proj/ccc/MetaTeacherControls/arkit_blendshapes.csv");

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "MetaTeacher")
	bool bLoop = true;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "MetaTeacher")
	bool bAutoPlay = true;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "MetaTeacher")
	float ValueScale = 1.25f;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "MetaTeacher")
	float BlinkScale = 1.6f;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "MetaTeacher")
	float JawScale = 1.0f;

	virtual void BeginPlay() override;
	virtual void Tick(float DeltaSeconds) override;

	UFUNCTION(BlueprintCallable, Category = "MetaTeacher")
	void Restart();

private:
	UPROPERTY()
	USkeletalMeshComponent* FaceComponent = nullptr;

	UPROPERTY()
	TArray<FMetaTeacherMorphFrame> Frames;

	float ElapsedSec = 0.0f;
	bool bLoaded = false;

	void FindFaceComponent();
	bool LoadCsv();
	void ApplyAtTime(float TimeSec);
	void ApplyMorph(FName MorphName, float Value);
	static TArray<FString> ParseCsvLine(const FString& Line);
	static float GetClampedValue(const TArray<FString>& Cells, const TMap<FString, int32>& Header, const FString& Column, float Scale);
};
