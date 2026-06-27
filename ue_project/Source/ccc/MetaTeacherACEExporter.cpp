#include "MetaTeacherACEExporter.h"

#include "ACERuntimeModule.h"
#include "ACEAudioCurveSourceComponent.h"
#include "AnimDataConsumer.h"
#include "AudioWaveFormatParser.h"
#include "HAL/PlatformProcess.h"
#include "Misc/FileHelper.h"
#include "Misc/Paths.h"

namespace
{
struct FMetaTeacherCurveRow
{
	double Timestamp = 0.0;
	TArray<float> Weights;
};

static FString ToTimecode(double Seconds)
{
	const int32 TotalFrames = FMath::Max(0, FMath::RoundToInt(Seconds * 30.0));
	const int32 Frames = TotalFrames % 30;
	const int32 TotalSeconds = TotalFrames / 30;
	const int32 Secs = TotalSeconds % 60;
	const int32 TotalMinutes = TotalSeconds / 60;
	const int32 Mins = TotalMinutes % 60;
	const int32 Hours = TotalMinutes / 60;
	return FString::Printf(TEXT("%02d:%02d:%02d:%02d"), Hours, Mins, Secs, Frames);
}

static FString CsvEscape(const FString& Value)
{
	if (!Value.Contains(TEXT(",")) && !Value.Contains(TEXT("\"")) && !Value.Contains(TEXT("\n")))
	{
		return Value;
	}
	FString Escaped = Value.Replace(TEXT("\""), TEXT("\"\""));
	return FString::Printf(TEXT("\"%s\""), *Escaped);
}

class FMetaTeacherACERecorder final : public IACEAnimDataConsumer
{
public:
	FMetaTeacherACERecorder()
	{
		DoneEvent = FPlatformProcess::GetSynchEventFromPool(false);
	}

	virtual ~FMetaTeacherACERecorder() override
	{
		if (DoneEvent)
		{
			FPlatformProcess::ReturnSynchEventToPool(DoneEvent);
			DoneEvent = nullptr;
		}
	}

	virtual void PrepareNewStream_AnyThread(int32 StreamID, uint32 SampleRate, int32 NumChannels, int32 SampleByteSize) override
	{
		FScopeLock Lock(&Mutex);
		Rows.Reset();
		Names.Reset();
		LastStreamID = StreamID;
		AudioSampleRate = SampleRate;
		AudioChannels = NumChannels;
		AudioBytesPerSample = SampleByteSize;
		bSawEnd = false;
	}

	virtual void ConsumeAnimData_AnyThread(const FACEAnimDataChunk& Chunk, int32 StreamID) override
	{
		FScopeLock Lock(&Mutex);
		LastStreamID = StreamID;

		if (Chunk.BlendShapeNames.Num() > 0)
		{
			Names.Reset(Chunk.BlendShapeNames.Num());
			for (const FName& Name : Chunk.BlendShapeNames)
			{
				Names.Add(Name);
			}
		}

		if (Chunk.BlendShapeWeights.Num() > 0)
		{
			FMetaTeacherCurveRow Row;
			Row.Timestamp = Chunk.Timestamp;
			Row.Weights.Reserve(Chunk.BlendShapeWeights.Num());
			for (float Weight : Chunk.BlendShapeWeights)
			{
				Row.Weights.Add(Weight);
			}
			Rows.Add(MoveTemp(Row));
		}

		if (Chunk.Status == EACEAnimDataStatus::OK_NO_MORE_DATA)
		{
			bSawEnd = true;
			if (DoneEvent)
			{
				DoneEvent->Trigger();
			}
		}
	}

	bool Wait(float TimeoutSeconds)
	{
		if (DoneEvent == nullptr)
		{
			return false;
		}
		return DoneEvent->Wait(FTimespan::FromSeconds(TimeoutSeconds));
	}

	bool WriteCsv(const FString& CsvPath)
	{
		FScopeLock Lock(&Mutex);
		if (Rows.IsEmpty())
		{
			return false;
		}

		const int32 NumDefaultCurves = UE_ARRAY_COUNT(UACEAudioCurveSourceComponent::CurveNames);
		const bool bHasGenericNames = !Names.IsEmpty() && Names[0].ToString().StartsWith(TEXT("Curve_"));
		if (Names.IsEmpty() || (bHasGenericNames && Names.Num() <= NumDefaultCurves))
		{
			const int32 NumWeights = Rows[0].Weights.Num();
			if (NumWeights <= NumDefaultCurves)
			{
				Names.Reset();
				Names.Reserve(NumWeights);
				for (int32 Index = 0; Index < NumWeights; ++Index)
				{
					Names.Add(UACEAudioCurveSourceComponent::CurveNames[Index]);
				}
			}
			else
			{
				Names.Reserve(NumWeights);
				for (int32 Index = 0; Index < NumWeights; ++Index)
				{
					Names.Add(FName(*FString::Printf(TEXT("Curve_%02d"), Index)));
				}
			}
		}

		TArray<FString> Lines;
		FString Header = TEXT("Timecode,BlendShapeCount");
		for (const FName& Name : Names)
		{
			Header += TEXT(",");
			Header += CsvEscape(Name.ToString());
		}
		Lines.Add(Header);

		for (const FMetaTeacherCurveRow& Row : Rows)
		{
			FString Line = ToTimecode(Row.Timestamp);
			Line += FString::Printf(TEXT(",%d"), Names.Num());
			for (int32 Index = 0; Index < Names.Num(); ++Index)
			{
				const float Value = Row.Weights.IsValidIndex(Index) ? Row.Weights[Index] : 0.0f;
				Line += FString::Printf(TEXT(",%.6f"), Value);
			}
			Lines.Add(Line);
		}

		return FFileHelper::SaveStringArrayToFile(Lines, *CsvPath);
	}

	int32 GetRowCount() const
	{
		FScopeLock Lock(&Mutex);
		return Rows.Num();
	}

	int32 GetCurveCount() const
	{
		FScopeLock Lock(&Mutex);
		return Names.Num();
	}

	bool SawEnd() const
	{
		FScopeLock Lock(&Mutex);
		return bSawEnd;
	}

private:
	mutable FCriticalSection Mutex;
	FEvent* DoneEvent = nullptr;
	TArray<FName> Names;
	TArray<FMetaTeacherCurveRow> Rows;
	int32 LastStreamID = INDEX_NONE;
	uint32 AudioSampleRate = 0;
	int32 AudioChannels = 0;
	int32 AudioBytesPerSample = 0;
	bool bSawEnd = false;
};
}

bool UMetaTeacherACEExporter::ExportA2FToLiveLinkCsv(const FString& WavPath, const FString& CsvPath, FName A2FProviderName, float TimeoutSeconds)
{
	TArray<uint8> FileData;
	if (!FFileHelper::LoadFileToArray(FileData, *WavPath))
	{
		UE_LOG(LogTemp, Error, TEXT("MetaTeacher ACE export: cannot read wav %s"), *WavPath);
		return false;
	}

	FWaveModInfo WaveInfo;
	FString Error;
	if (!WaveInfo.ReadWaveInfo(FileData.GetData(), FileData.Num(), &Error))
	{
		UE_LOG(LogTemp, Error, TEXT("MetaTeacher ACE export: bad wav %s: %s"), *WavPath, *Error);
		return false;
	}

	FMetaTeacherACERecorder Recorder;
	const bool bSent = [&]() -> bool
	{
		if (*WaveInfo.pFormatTag == 3 && *WaveInfo.pBitsPerSample == 32)
		{
			TArrayView<const float> Samples(reinterpret_cast<const float*>(WaveInfo.SampleDataStart), WaveInfo.SampleDataSize / sizeof(float));
			return FACERuntimeModule::Get().AnimateFromAudioSamples(&Recorder, Samples, *WaveInfo.pChannels, *WaveInfo.pSamplesPerSec, true, FAudio2FaceEmotion(), nullptr, A2FProviderName);
		}
		if (*WaveInfo.pBitsPerSample == 16)
		{
			TArrayView<const int16> Samples(reinterpret_cast<const int16*>(WaveInfo.SampleDataStart), WaveInfo.SampleDataSize / sizeof(int16));
			return FACERuntimeModule::Get().AnimateFromAudioSamples(&Recorder, Samples, *WaveInfo.pChannels, *WaveInfo.pSamplesPerSec, true, FAudio2FaceEmotion(), nullptr, A2FProviderName);
		}
		UE_LOG(LogTemp, Error, TEXT("MetaTeacher ACE export: unsupported wav bits=%d format=%d"), *WaveInfo.pBitsPerSample, *WaveInfo.pFormatTag);
		return false;
	}();

	if (!bSent)
	{
		UE_LOG(LogTemp, Error, TEXT("MetaTeacher ACE export: AnimateFromAudioSamples failed provider=%s"), *A2FProviderName.ToString());
		return false;
	}

	if (!Recorder.SawEnd())
	{
		Recorder.Wait(FMath::Max(1.0f, TimeoutSeconds));
	}

	if (!Recorder.WriteCsv(CsvPath))
	{
		UE_LOG(LogTemp, Error, TEXT("MetaTeacher ACE export: no curves written rows=%d curves=%d"), Recorder.GetRowCount(), Recorder.GetCurveCount());
		return false;
	}

	UE_LOG(LogTemp, Display, TEXT("MetaTeacher ACE export: wrote %s rows=%d curves=%d"), *CsvPath, Recorder.GetRowCount(), Recorder.GetCurveCount());
	return true;
}
