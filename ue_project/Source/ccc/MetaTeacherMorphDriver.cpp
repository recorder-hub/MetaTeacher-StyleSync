// Copyright Epic Games, Inc. All Rights Reserved.

#include "MetaTeacherMorphDriver.h"

#include "Components/SkeletalMeshComponent.h"
#include "EngineUtils.h"
#include "Engine/World.h"
#include "GameFramework/Actor.h"
#include "HAL/FileManager.h"
#include "Misc/FileHelper.h"

AMetaTeacherMorphDriver::AMetaTeacherMorphDriver()
{
	PrimaryActorTick.bCanEverTick = true;
	PrimaryActorTick.TickGroup = TG_PostUpdateWork;
}

void AMetaTeacherMorphDriver::BeginPlay()
{
	Super::BeginPlay();
	Restart();
}

void AMetaTeacherMorphDriver::Restart()
{
	ElapsedSec = 0.0f;
	Frames.Reset();
	FaceComponent = nullptr;
	FindFaceComponent();
	bLoaded = LoadCsv();
	if (FaceComponent)
	{
		FaceComponent->SetForcedLOD(1);
		FaceComponent->SetUpdateAnimationInEditor(true);
	}
}

void AMetaTeacherMorphDriver::Tick(float DeltaSeconds)
{
	Super::Tick(DeltaSeconds);

	if (!bAutoPlay)
	{
		return;
	}
	if (!FaceComponent)
	{
		FindFaceComponent();
	}
	if (!bLoaded)
	{
		bLoaded = LoadCsv();
	}
	if (!FaceComponent || Frames.Num() == 0)
	{
		return;
	}

	ElapsedSec += DeltaSeconds;
	const float Duration = Frames.Last().TimeSec;
	float EvalTime = ElapsedSec;
	if (bLoop && Duration > 0.0f)
	{
		EvalTime = FMath::Fmod(ElapsedSec, Duration);
	}
	else
	{
		EvalTime = FMath::Min(ElapsedSec, Duration);
	}
	ApplyAtTime(EvalTime);
}

void AMetaTeacherMorphDriver::FindFaceComponent()
{
	if (!GetWorld())
	{
		return;
	}

	for (TActorIterator<AActor> It(GetWorld()); It; ++It)
	{
		AActor* Actor = *It;
		if (!Actor)
		{
			continue;
		}

		if (!Actor->GetActorLabel().StartsWith(TargetActorLabelPrefix))
		{
			continue;
		}

		TArray<USkeletalMeshComponent*> Components;
		Actor->GetComponents<USkeletalMeshComponent>(Components);
		for (USkeletalMeshComponent* Component : Components)
		{
			if (Component && Component->GetName() == TEXT("Face"))
			{
				FaceComponent = Component;
				UE_LOG(LogTemp, Display, TEXT("[MetaTeacherMorphDriver] Found face component on %s"), *Actor->GetActorLabel());
				return;
			}
		}
	}
}

bool AMetaTeacherMorphDriver::LoadCsv()
{
	if (Frames.Num() > 0)
	{
		return true;
	}

	FString Text;
	if (!FFileHelper::LoadFileToString(Text, *CsvAbsolutePath))
	{
		UE_LOG(LogTemp, Warning, TEXT("[MetaTeacherMorphDriver] Could not read CSV: %s"), *CsvAbsolutePath);
		return false;
	}

	TArray<FString> Lines;
	Text.ParseIntoArrayLines(Lines, false);
	if (Lines.Num() < 2)
	{
		return false;
	}

	const TArray<FString> HeaderCells = ParseCsvLine(Lines[0]);
	TMap<FString, int32> Header;
	for (int32 Index = 0; Index < HeaderCells.Num(); ++Index)
	{
		Header.Add(HeaderCells[Index], Index);
	}

	for (int32 LineIndex = 1; LineIndex < Lines.Num(); ++LineIndex)
	{
		const TArray<FString> Cells = ParseCsvLine(Lines[LineIndex]);
		const int32* TimeIndex = Header.Find(TEXT("time_sec"));
		if (!TimeIndex || !Cells.IsValidIndex(*TimeIndex))
		{
			continue;
		}

		FMetaTeacherMorphFrame Frame;
		Frame.TimeSec = FCString::Atof(*Cells[*TimeIndex]);

		const float BlinkL = GetClampedValue(Cells, Header, TEXT("eyeBlinkLeft"), BlinkScale);
		const float BlinkR = GetClampedValue(Cells, Header, TEXT("eyeBlinkRight"), BlinkScale);
		const float JawOpen = GetClampedValue(Cells, Header, TEXT("jawOpen"), JawScale);
		const float SmileL = GetClampedValue(Cells, Header, TEXT("mouthSmileLeft"), ValueScale);
		const float SmileR = GetClampedValue(Cells, Header, TEXT("mouthSmileRight"), ValueScale);
		const float BrowDownL = GetClampedValue(Cells, Header, TEXT("browDownLeft"), ValueScale);
		const float BrowDownR = GetClampedValue(Cells, Header, TEXT("browDownRight"), ValueScale);
		const float BrowUpL = GetClampedValue(Cells, Header, TEXT("browOuterUpLeft"), ValueScale);
		const float BrowUpR = GetClampedValue(Cells, Header, TEXT("browOuterUpRight"), ValueScale);
		const float Funnel = GetClampedValue(Cells, Header, TEXT("mouthFunnel"), ValueScale);
		const float Pucker = GetClampedValue(Cells, Header, TEXT("mouthPucker"), ValueScale);
		const float LowerL = GetClampedValue(Cells, Header, TEXT("mouthLowerDownLeft"), ValueScale);
		const float LowerR = GetClampedValue(Cells, Header, TEXT("mouthLowerDownRight"), ValueScale);
		const float UpperL = GetClampedValue(Cells, Header, TEXT("mouthUpperUpLeft"), ValueScale);
		const float UpperR = GetClampedValue(Cells, Header, TEXT("mouthUpperUpRight"), ValueScale);

		Frame.Values.Add(TEXT("head_lod0_mesh__eye_blink_L"), BlinkL);
		Frame.Values.Add(TEXT("head_lod0_mesh__eye_blink_R"), BlinkR);
		Frame.Values.Add(TEXT("head_lod0_mesh__mouth_cornerPull_left"), SmileL);
		Frame.Values.Add(TEXT("head_lod0_mesh__mouth_cornerPull_right"), SmileR);
		Frame.Values.Add(TEXT("head_lod0_mesh__brow_down_L"), BrowDownL);
		Frame.Values.Add(TEXT("head_lod0_mesh__brow_down_R"), BrowDownR);
		Frame.Values.Add(TEXT("head_lod0_mesh__brow_raiseOuter_left"), BrowUpL);
		Frame.Values.Add(TEXT("head_lod0_mesh__brow_raiseOuter_right"), BrowUpR);
		Frame.Values.Add(TEXT("head_lod0_mesh__mouth_funnel_UL"), Funnel);
		Frame.Values.Add(TEXT("head_lod0_mesh__mouth_funnel_UR"), Funnel);
		Frame.Values.Add(TEXT("head_lod0_mesh__mouth_funnel_DL"), Funnel);
		Frame.Values.Add(TEXT("head_lod0_mesh__mouth_funnel_DR"), Funnel);
		Frame.Values.Add(TEXT("head_lod0_mesh__mouth_lipsPurse_UL"), Pucker);
		Frame.Values.Add(TEXT("head_lod0_mesh__mouth_lipsPurse_UR"), Pucker);
		Frame.Values.Add(TEXT("head_lod0_mesh__mouth_lipsPurse_DL"), Pucker);
		Frame.Values.Add(TEXT("head_lod0_mesh__mouth_lipsPurse_DR"), Pucker);
		Frame.Values.Add(TEXT("head_lod0_mesh__mouth_lowerLipDepress_left"), LowerL);
		Frame.Values.Add(TEXT("head_lod0_mesh__mouth_lowerLipDepress_right"), LowerR);
		Frame.Values.Add(TEXT("head_lod0_mesh__mouth_upperLipRaise_left"), UpperL);
		Frame.Values.Add(TEXT("head_lod0_mesh__mouth_upperLipRaise_right"), UpperR);
		Frame.Values.Add(TEXT("head_lod0_mesh__MupperLipRaise_Jopen_L"), FMath::Max(JawOpen, UpperL));
		Frame.Values.Add(TEXT("head_lod0_mesh__MupperLipRaise_Jopen_R"), FMath::Max(JawOpen, UpperR));
		Frame.Values.Add(TEXT("head_lod0_mesh__MlowerLipDepress_Jopen_L"), FMath::Max(JawOpen, LowerL));
		Frame.Values.Add(TEXT("head_lod0_mesh__MlowerLipDepress_Jopen_R"), FMath::Max(JawOpen, LowerR));

		Frames.Add(MoveTemp(Frame));
	}

	UE_LOG(LogTemp, Display, TEXT("[MetaTeacherMorphDriver] Loaded %d frames from %s"), Frames.Num(), *CsvAbsolutePath);
	return Frames.Num() > 0;
}

void AMetaTeacherMorphDriver::ApplyAtTime(float TimeSec)
{
	int32 Index = 0;
	while (Index + 1 < Frames.Num() && Frames[Index + 1].TimeSec <= TimeSec)
	{
		++Index;
	}

	const FMetaTeacherMorphFrame& A = Frames[Index];
	const FMetaTeacherMorphFrame& B = Frames[FMath::Min(Index + 1, Frames.Num() - 1)];
	const float Span = FMath::Max(B.TimeSec - A.TimeSec, 0.0001f);
	const float Alpha = FMath::Clamp((TimeSec - A.TimeSec) / Span, 0.0f, 1.0f);

	for (const TPair<FName, float>& Pair : A.Values)
	{
		const float* BValue = B.Values.Find(Pair.Key);
		const float Value = BValue ? FMath::Lerp(Pair.Value, *BValue, Alpha) : Pair.Value;
		ApplyMorph(Pair.Key, Value);
	}
}

void AMetaTeacherMorphDriver::ApplyMorph(FName MorphName, float Value)
{
	if (FaceComponent)
	{
		FaceComponent->SetMorphTarget(MorphName, FMath::Clamp(Value, 0.0f, 1.0f), false);
	}
}

TArray<FString> AMetaTeacherMorphDriver::ParseCsvLine(const FString& Line)
{
	TArray<FString> Cells;
	FString Current;
	bool bInQuotes = false;

	for (int32 Index = 0; Index < Line.Len(); ++Index)
	{
		const TCHAR C = Line[Index];
		if (C == TEXT('"'))
		{
			if (bInQuotes && Index + 1 < Line.Len() && Line[Index + 1] == TEXT('"'))
			{
				Current.AppendChar(TEXT('"'));
				++Index;
			}
			else
			{
				bInQuotes = !bInQuotes;
			}
		}
		else if (C == TEXT(',') && !bInQuotes)
		{
			Cells.Add(Current);
			Current.Reset();
		}
		else
		{
			Current.AppendChar(C);
		}
	}
	Cells.Add(Current);
	return Cells;
}

float AMetaTeacherMorphDriver::GetClampedValue(const TArray<FString>& Cells, const TMap<FString, int32>& Header, const FString& Column, float Scale)
{
	const int32* Index = Header.Find(Column);
	if (!Index || !Cells.IsValidIndex(*Index))
	{
		return 0.0f;
	}
	return FMath::Clamp(FCString::Atof(*Cells[*Index]) * Scale, 0.0f, 1.0f);
}
