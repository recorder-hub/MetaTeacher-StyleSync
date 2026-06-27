#include "MetaTeacherSimpleDialogueUIActor.h"

#include "MetaTeacherSafeControlRigValueOverlayPlayer.h"

#include "Async/Async.h"
#include "Audio.h"
#include "Blueprint/WidgetTree.h"
#include "Components/AudioComponent.h"
#include "Components/Border.h"
#include "Components/Button.h"
#include "Components/CanvasPanel.h"
#include "Components/CanvasPanelSlot.h"
#include "Components/EditableTextBox.h"
#include "Components/HorizontalBox.h"
#include "Components/HorizontalBoxSlot.h"
#include "Components/ScrollBox.h"
#include "Components/SizeBox.h"
#include "Components/TextBlock.h"
#include "Components/VerticalBox.h"
#include "Components/VerticalBoxSlot.h"
#include "Dom/JsonObject.h"
#include "Engine/Engine.h"
#include "Engine/GameViewportClient.h"
#include "EngineUtils.h"
#include "GameFramework/PlayerController.h"
#include "Styling/CoreStyle.h"
#include "Widgets/Input/SButton.h"
#include "Widgets/Input/SEditableTextBox.h"
#include "Widgets/Layout/SBorder.h"
#include "Widgets/Layout/SBox.h"
#include "Widgets/Layout/SScrollBox.h"
#include "Widgets/Layout/SSpacer.h"
#include "Widgets/SBoxPanel.h"
#include "Widgets/SOverlay.h"
#include "Widgets/Text/STextBlock.h"
#include "IPAddress.h"
#include "Kismet/GameplayStatics.h"
#include "Misc/FileHelper.h"
#include "Misc/Paths.h"
#include "Misc/ScopeExit.h"
#include "Serialization/JsonReader.h"
#include "Serialization/JsonSerializer.h"
#include "Serialization/JsonWriter.h"
#include "SocketSubsystem.h"
#include "Sockets.h"
#include "Sound/SoundWaveProcedural.h"

namespace
{
TWeakObjectPtr<UAudioComponent> GMetaTeacherSimpleAudioComponent;
TWeakObjectPtr<AMetaTeacherSimpleDialogueUIActor> GMetaTeacherSimpleSlateOwner;
TSharedPtr<SWidget> GMetaTeacherSimpleSlateRoot;
TSharedPtr<SVerticalBox> GMetaTeacherSimpleSlateMessageList;
TSharedPtr<SScrollBox> GMetaTeacherSimpleSlateScrollBox;
TSharedPtr<SEditableTextBox> GMetaTeacherSimpleSlateInputTextBox;
TSharedPtr<STextBlock> GMetaTeacherSimpleSlateStyleText;
TSharedPtr<STextBlock> GMetaTeacherSimpleSlateStatusText;

struct FMetaTeacherSimpleHttpResult
{
	bool bWasSuccessful = false;
	int32 ResponseCode = 0;
	FString Content;
	FString ErrorMessage;
};

bool ParseSimpleLocalUrl(const FString& Url, FString& OutHost, int32& OutPort, FString& OutPath, FString& OutError)
{
	FString Remainder = Url;
	if (!Remainder.RemoveFromStart(TEXT("http://"), ESearchCase::IgnoreCase))
	{
		OutError = TEXT("Only http:// URLs are supported by the simple UI direct socket client.");
		return false;
	}

	FString HostAndPort;
	if (!Remainder.Split(TEXT("/"), &HostAndPort, &OutPath))
	{
		HostAndPort = Remainder;
		OutPath = TEXT("");
	}
	OutPath = TEXT("/") + OutPath;

	FString PortString;
	if (HostAndPort.Split(TEXT(":"), &OutHost, &PortString))
	{
		OutPort = FCString::Atoi(*PortString);
	}
	else
	{
		OutHost = HostAndPort;
		OutPort = 80;
	}

	if (OutHost.Equals(TEXT("localhost"), ESearchCase::IgnoreCase))
	{
		OutHost = TEXT("127.0.0.1");
	}

	if (!OutHost.Equals(TEXT("127.0.0.1")) || OutPort <= 0 || OutPath.IsEmpty())
	{
		OutError = FString::Printf(TEXT("Direct socket mode only supports 127.0.0.1 URLs, got %s"), *Url);
		return false;
	}

	return true;
}

bool TryGetExpectedResponseByteCount(const TArray<uint8>& Bytes, int32& OutExpectedBytes)
{
	OutExpectedBytes = 0;
	int32 HeaderEnd = INDEX_NONE;
	int32 SeparatorBytes = 0;
	for (int32 Index = 0; Index + 3 < Bytes.Num(); ++Index)
	{
		if (Bytes[Index] == '\r' && Bytes[Index + 1] == '\n' && Bytes[Index + 2] == '\r' && Bytes[Index + 3] == '\n')
		{
			HeaderEnd = Index;
			SeparatorBytes = 4;
			break;
		}
		if (Bytes[Index] == '\n' && Bytes[Index + 1] == '\n')
		{
			HeaderEnd = Index;
			SeparatorBytes = 2;
			break;
		}
	}

	if (HeaderEnd == INDEX_NONE)
	{
		return false;
	}

	TArray<uint8> HeaderBytes;
	HeaderBytes.Append(Bytes.GetData(), HeaderEnd);
	HeaderBytes.Add(0);
	const FString HeaderText = UTF8_TO_TCHAR(reinterpret_cast<const ANSICHAR*>(HeaderBytes.GetData()));
	TArray<FString> HeaderLines;
	HeaderText.ParseIntoArrayLines(HeaderLines);
	for (const FString& HeaderLine : HeaderLines)
	{
		FString Key;
		FString Value;
		if (HeaderLine.Split(TEXT(":"), &Key, &Value)
			&& Key.TrimStartAndEnd().Equals(TEXT("Content-Length"), ESearchCase::IgnoreCase))
		{
			const int32 ContentLength = FCString::Atoi(*Value.TrimStartAndEnd());
			if (ContentLength >= 0)
			{
				OutExpectedBytes = HeaderEnd + SeparatorBytes + ContentLength;
				return true;
			}
		}
	}
	return false;
}

FMetaTeacherSimpleHttpResult RequestSimpleLocalBySocket(
	const FString& Verb,
	const FString& Url,
	const FString& Body,
	double ResponseTimeoutSec)
{
	FMetaTeacherSimpleHttpResult Result;

	FString Host;
	int32 Port = 0;
	FString Path;
	if (!ParseSimpleLocalUrl(Url, Host, Port, Path, Result.ErrorMessage))
	{
		return Result;
	}

	ISocketSubsystem* SocketSubsystem = ISocketSubsystem::Get(PLATFORM_SOCKETSUBSYSTEM);
	if (!SocketSubsystem)
	{
		Result.ErrorMessage = TEXT("Socket subsystem is not available.");
		return Result;
	}

	bool bAddressValid = false;
	TSharedRef<FInternetAddr> Address = SocketSubsystem->CreateInternetAddr();
	Address->SetIp(*Host, bAddressValid);
	Address->SetPort(Port);
	if (!bAddressValid)
	{
		Result.ErrorMessage = FString::Printf(TEXT("Invalid backend address: %s"), *Host);
		return Result;
	}

	FSocket* Socket = SocketSubsystem->CreateSocket(NAME_Stream, TEXT("MetaTeacherSimpleDialogueBackend"), Address->GetProtocolType());
	if (!Socket)
	{
		Result.ErrorMessage = TEXT("Failed to create TCP socket.");
		return Result;
	}

	ON_SCOPE_EXIT
	{
		Socket->Close();
		SocketSubsystem->DestroySocket(Socket);
	};

	Socket->SetNonBlocking(false);
	int32 ActualSendBufferSize = 0;
	int32 ActualReceiveBufferSize = 0;
	Socket->SetSendBufferSize(64 * 1024, ActualSendBufferSize);
	Socket->SetReceiveBufferSize(512 * 1024, ActualReceiveBufferSize);

	if (!Socket->Connect(*Address))
	{
		Result.ErrorMessage = FString::Printf(TEXT("Failed to connect to %s:%d"), *Host, Port);
		return Result;
	}

	FTCHARToUTF8 BodyUtf8(*Body);
	const int32 BodyByteCount = BodyUtf8.Length();
	const FString Header = Verb.Equals(TEXT("GET"), ESearchCase::IgnoreCase)
		? FString::Printf(
			TEXT("GET %s HTTP/1.1\r\nHost: %s:%d\r\nAccept: application/json\r\nConnection: close\r\n\r\n"),
			*Path,
			*Host,
			Port)
		: FString::Printf(
			TEXT("%s %s HTTP/1.1\r\nHost: %s:%d\r\nContent-Type: application/json; charset=utf-8\r\nAccept: application/json\r\nConnection: close\r\nContent-Length: %d\r\n\r\n"),
			*Verb,
			*Path,
			*Host,
			Port,
			BodyByteCount);
	FTCHARToUTF8 HeaderUtf8(*Header);

	TArray<uint8> RequestBytes;
	RequestBytes.Append(reinterpret_cast<const uint8*>(HeaderUtf8.Get()), HeaderUtf8.Length());
	if (BodyByteCount > 0)
	{
		RequestBytes.Append(reinterpret_cast<const uint8*>(BodyUtf8.Get()), BodyByteCount);
	}

	int32 TotalSent = 0;
	while (TotalSent < RequestBytes.Num())
	{
		int32 BytesSent = 0;
		if (!Socket->Send(RequestBytes.GetData() + TotalSent, RequestBytes.Num() - TotalSent, BytesSent) || BytesSent <= 0)
		{
			Result.ErrorMessage = TEXT("Failed while sending local backend request.");
			return Result;
		}
		TotalSent += BytesSent;
	}

	TArray<uint8> ResponseBytes;
	uint8 Buffer[8192];
	const double DeadlineTime = FPlatformTime::Seconds() + FMath::Max(1.0, ResponseTimeoutSec);
	while (FPlatformTime::Seconds() < DeadlineTime)
	{
		if (!Socket->Wait(ESocketWaitConditions::WaitForRead, FTimespan::FromMilliseconds(250)))
		{
			int32 ExpectedBytes = 0;
			if (ResponseBytes.Num() > 0
				&& TryGetExpectedResponseByteCount(ResponseBytes, ExpectedBytes)
				&& ResponseBytes.Num() >= ExpectedBytes)
			{
				break;
			}
			continue;
		}

		int32 BytesRead = 0;
		if (!Socket->Recv(Buffer, sizeof(Buffer), BytesRead, ESocketReceiveFlags::None) || BytesRead <= 0)
		{
			if (ResponseBytes.Num() > 0)
			{
				break;
			}
			continue;
		}
		ResponseBytes.Append(Buffer, BytesRead);

		int32 ExpectedBytes = 0;
		if (TryGetExpectedResponseByteCount(ResponseBytes, ExpectedBytes) && ResponseBytes.Num() >= ExpectedBytes)
		{
			break;
		}
	}

	if (ResponseBytes.IsEmpty())
	{
		Result.ErrorMessage = TEXT("Local backend returned an empty TCP response.");
		return Result;
	}

	int32 HeaderEnd = INDEX_NONE;
	int32 SeparatorBytes = 0;
	for (int32 Index = 0; Index + 3 < ResponseBytes.Num(); ++Index)
	{
		if (ResponseBytes[Index] == '\r' && ResponseBytes[Index + 1] == '\n' && ResponseBytes[Index + 2] == '\r' && ResponseBytes[Index + 3] == '\n')
		{
			HeaderEnd = Index;
			SeparatorBytes = 4;
			break;
		}
		if (ResponseBytes[Index] == '\n' && ResponseBytes[Index + 1] == '\n')
		{
			HeaderEnd = Index;
			SeparatorBytes = 2;
			break;
		}
	}

	if (HeaderEnd == INDEX_NONE)
	{
		Result.ErrorMessage = TEXT("Backend response had no HTTP header terminator.");
		return Result;
	}

	TArray<uint8> HeaderBytes;
	HeaderBytes.Append(ResponseBytes.GetData(), HeaderEnd);
	HeaderBytes.Add(0);
	const FString HeaderText = UTF8_TO_TCHAR(reinterpret_cast<const ANSICHAR*>(HeaderBytes.GetData()));

	TArray<FString> HeaderLines;
	HeaderText.ParseIntoArrayLines(HeaderLines);
	if (HeaderLines.Num() > 0)
	{
		TArray<FString> StatusParts;
		HeaderLines[0].ParseIntoArrayWS(StatusParts);
		if (StatusParts.Num() >= 2)
		{
			Result.ResponseCode = FCString::Atoi(*StatusParts[1]);
		}
	}

	const int32 BodyStart = HeaderEnd + SeparatorBytes;
	const int32 BodyBytes = FMath::Max(0, ResponseBytes.Num() - BodyStart);
	TArray<uint8> BodyData;
	if (BodyBytes > 0)
	{
		BodyData.Append(ResponseBytes.GetData() + BodyStart, BodyBytes);
	}
	BodyData.Add(0);
	Result.Content = UTF8_TO_TCHAR(reinterpret_cast<const ANSICHAR*>(BodyData.GetData()));
	Result.bWasSuccessful = Result.ResponseCode >= 200 && Result.ResponseCode < 300 && !Result.Content.TrimStartAndEnd().IsEmpty();
	if (!Result.bWasSuccessful && Result.ErrorMessage.IsEmpty())
	{
		Result.ErrorMessage = FString::Printf(TEXT("Backend returned HTTP %d."), Result.ResponseCode);
	}
	return Result;
}

bool PlaySimpleLocalPcmWav2D(const UObject* WorldContextObject, const FString& WavPath, FString& OutError)
{
	TArray<uint8> WavBytes;
	if (!FFileHelper::LoadFileToArray(WavBytes, *WavPath) || WavBytes.IsEmpty())
	{
		OutError = FString::Printf(TEXT("Could not read WAV: %s"), *WavPath);
		return false;
	}

	FWaveModInfo WaveInfo;
	if (!WaveInfo.ReadWaveInfo(WavBytes.GetData(), WavBytes.Num(), &OutError))
	{
		OutError = FString::Printf(TEXT("Invalid WAV %s: %s"), *WavPath, *OutError);
		return false;
	}

	if (!WaveInfo.pFormatTag
		|| *WaveInfo.pFormatTag != FWaveModInfo::WAVE_INFO_FORMAT_PCM
		|| !WaveInfo.pBitsPerSample
		|| *WaveInfo.pBitsPerSample != 16
		|| !WaveInfo.pSamplesPerSec
		|| !WaveInfo.pChannels
		|| !WaveInfo.SampleDataStart
		|| WaveInfo.SampleDataSize == 0)
	{
		OutError = TEXT("Direct playback requires a non-empty 16-bit PCM WAV.");
		return false;
	}

	if (GMetaTeacherSimpleAudioComponent.IsValid())
	{
		GMetaTeacherSimpleAudioComponent->Stop();
	}

	const int32 SampleRate = static_cast<int32>(*WaveInfo.pSamplesPerSec);
	const int32 NumChannels = static_cast<int32>(*WaveInfo.pChannels);
	const int32 BytesPerSample = static_cast<int32>(*WaveInfo.pBitsPerSample / 8);
	USoundWaveProcedural* SoundWave = NewObject<USoundWaveProcedural>();
	SoundWave->SetSampleRate(SampleRate);
	SoundWave->NumChannels = NumChannels;
	SoundWave->Duration = static_cast<float>(WaveInfo.SampleDataSize)
		/ static_cast<float>(SampleRate * NumChannels * BytesPerSample);
	SoundWave->SoundGroup = SOUNDGROUP_Voice;
	SoundWave->bLooping = false;
	SoundWave->bCanProcessAsync = true;
	SoundWave->QueueAudio(WaveInfo.SampleDataStart, static_cast<int32>(WaveInfo.SampleDataSize));

	UAudioComponent* AudioComponent = UGameplayStatics::SpawnSound2D(
		WorldContextObject,
		SoundWave,
		1.0f,
		1.0f,
		0.0f,
		nullptr,
		false,
		true);
	if (!AudioComponent)
	{
		OutError = TEXT("UE could not create a runtime AudioComponent.");
		return false;
	}

	AudioComponent->bIsUISound = true;
	AudioComponent->bAllowSpatialization = false;
	GMetaTeacherSimpleAudioComponent = AudioComponent;
	return true;
}

FString JsonStringField(const TSharedPtr<FJsonObject>& JsonObject, const TCHAR* Name)
{
	FString Value;
	if (JsonObject.IsValid())
	{
		JsonObject->TryGetStringField(Name, Value);
	}
	return Value;
}

FString CompactWhitespace(FString Text)
{
	Text.ReplaceInline(TEXT("\r"), TEXT(" "));
	Text.ReplaceInline(TEXT("\n"), TEXT(" "));
	Text.ReplaceInline(TEXT("\t"), TEXT(" "));
	while (Text.Contains(TEXT("  ")))
	{
		Text.ReplaceInline(TEXT("  "), TEXT(" "));
	}
	return Text.TrimStartAndEnd();
}

FString ShortAutoStyleLabel(const FString& StyleId, const FString& StyleLabel)
{
	if (StyleId.Equals(TEXT("encouraging_smile"), ESearchCase::IgnoreCase)
		|| StyleLabel.Contains(TEXT("Encouraging"), ESearchCase::IgnoreCase)
		|| StyleLabel.Contains(TEXT("Smile"), ESearchCase::IgnoreCase))
	{
		return TEXT("Encouraging");
	}
	if (StyleId.Equals(TEXT("questioning_prompt"), ESearchCase::IgnoreCase)
		|| StyleLabel.Contains(TEXT("Question"), ESearchCase::IgnoreCase))
	{
		return TEXT("Question");
	}
	if (StyleId.Equals(TEXT("correction_serious"), ESearchCase::IgnoreCase)
		|| StyleLabel.Contains(TEXT("Correction"), ESearchCase::IgnoreCase)
		|| StyleLabel.Contains(TEXT("Serious"), ESearchCase::IgnoreCase))
	{
		return TEXT("Serious");
	}
	if (StyleId.Equals(TEXT("thinking_pause"), ESearchCase::IgnoreCase)
		|| StyleLabel.Contains(TEXT("Thinking"), ESearchCase::IgnoreCase))
	{
		return TEXT("Thinking");
	}
	return TEXT("Calm");
}

void AddWrappedAutoStyleLines(TArray<FString>& Lines, const FString& Label, const FString& Text)
{
	FString Remaining = Text;
	while (!Remaining.IsEmpty())
	{
		int32 SplitIndex = INDEX_NONE;
		const int32 SearchLimit = FMath::Min(56, Remaining.Len());
		for (int32 Index = 0; Index < SearchLimit; ++Index)
		{
			const TCHAR Ch = Remaining[Index];
			if (Ch == TEXT('。') || Ch == TEXT('！') || Ch == TEXT('？') || Ch == TEXT(';') || Ch == TEXT('；'))
			{
				SplitIndex = Index + 1;
				break;
			}
		}

		if (SplitIndex == INDEX_NONE)
		{
			SplitIndex = Remaining.Len() <= 56 ? Remaining.Len() : 56;
		}

		FString Part = Remaining.Left(SplitIndex).TrimStartAndEnd();
		if (!Part.IsEmpty())
		{
			Lines.Add(FString::Printf(TEXT("[%s] %s"), *Label, *Part));
		}
		Remaining = Remaining.Mid(SplitIndex).TrimStartAndEnd();
	}
}

FString BuildAutoStylePlanMessage(const TSharedPtr<FJsonObject>& JsonObject)
{
	if (!JsonObject.IsValid())
	{
		return FString();
	}

	const TArray<TSharedPtr<FJsonValue>>* SegmentValues = nullptr;
	if (!JsonObject->TryGetArrayField(TEXT("style_segments"), SegmentValues))
	{
		const TSharedPtr<FJsonObject>* PlanObject = nullptr;
		if (JsonObject->TryGetObjectField(TEXT("auto_style_plan"), PlanObject) && PlanObject && PlanObject->IsValid())
		{
			(*PlanObject)->TryGetArrayField(TEXT("segments"), SegmentValues);
		}
	}

	if (!SegmentValues || SegmentValues->Num() == 0)
	{
		return FString();
	}

	TArray<FString> Lines;
	Lines.Add(TEXT("Auto Style Plan"));
	for (const TSharedPtr<FJsonValue>& SegmentValue : *SegmentValues)
	{
		const TSharedPtr<FJsonObject> SegmentObject = SegmentValue.IsValid() ? SegmentValue->AsObject() : nullptr;
		if (!SegmentObject.IsValid())
		{
			continue;
		}

		const FString StyleId = JsonStringField(SegmentObject, TEXT("style_id"));
		const FString StyleLabel = JsonStringField(SegmentObject, TEXT("style_label"));
		FString Text = CompactWhitespace(JsonStringField(SegmentObject, TEXT("text")));
		if (Text.IsEmpty())
		{
			Text = CompactWhitespace(JsonStringField(SegmentObject, TEXT("tts_text")));
		}
		if (Text.IsEmpty())
		{
			continue;
		}
		AddWrappedAutoStyleLines(Lines, ShortAutoStyleLabel(StyleId, StyleLabel), Text);
	}

	return Lines.Num() > 1 ? FString::Join(Lines, TEXT("\n")) : FString();
}

void AppendSimpleSlateLine(const FString& Speaker, const FString& Message)
{
	if (!GMetaTeacherSimpleSlateMessageList.IsValid())
	{
		return;
	}

	const bool bUser = Speaker.Equals(TEXT("You"), ESearchCase::IgnoreCase);
	const bool bSystem = Speaker.Equals(TEXT("System"), ESearchCase::IgnoreCase);
	const bool bPlan = Speaker.Equals(TEXT("Plan"), ESearchCase::IgnoreCase);
	const FLinearColor BubbleColor = bUser
		? FLinearColor(0.26f, 0.69f, 0.46f, 0.98f)
		: (bSystem ? FLinearColor(0.35f, 0.40f, 0.48f, 0.94f)
			: (bPlan ? FLinearColor(0.18f, 0.24f, 0.32f, 0.96f) : FLinearColor(0.88f, 0.90f, 0.93f, 0.98f)));
	const FLinearColor TextColor = (bUser || bSystem || bPlan)
		? FLinearColor::White
		: FLinearColor(0.12f, 0.14f, 0.16f, 1.0f);

	TSharedRef<SHorizontalBox> Row = SNew(SHorizontalBox);
	if (bUser)
	{
		Row->AddSlot().FillWidth(1.0f)[SNew(SSpacer)];
	}

	Row->AddSlot()
	.AutoWidth()
	[
		SNew(SBox)
		.MaxDesiredWidth(bPlan ? 350.0f : 310.0f)
		[
			SNew(SBorder)
			.BorderImage(FCoreStyle::Get().GetBrush(TEXT("WhiteBrush")))
			.BorderBackgroundColor(BubbleColor)
			.Padding(FMargin(11.0f, 8.0f))
			[
				SNew(STextBlock)
				.Text(FText::FromString(Message))
				.AutoWrapText(true)
				.WrapTextAt(bPlan ? 332.0f : 292.0f)
				.ColorAndOpacity(FSlateColor(TextColor))
			]
		]
	];

	if (!bUser)
	{
		Row->AddSlot().FillWidth(1.0f)[SNew(SSpacer)];
	}

	GMetaTeacherSimpleSlateMessageList->AddSlot()
	.AutoHeight()
	.Padding(FMargin(0.0f, 0.0f, 0.0f, 10.0f))
	[
		Row
	];

	if (GMetaTeacherSimpleSlateScrollBox.IsValid())
	{
		GMetaTeacherSimpleSlateScrollBox->ScrollToEnd();
	}
}

void SetSimpleSlateBusy(bool bBusy)
{
	if (GMetaTeacherSimpleSlateStatusText.IsValid())
	{
		const FString Label = GMetaTeacherSimpleSlateOwner.IsValid() && GMetaTeacherSimpleSlateOwner->bHasExplicitStyleSelection
			? GMetaTeacherSimpleSlateOwner->GetTeacherStyleDisplayName(GMetaTeacherSimpleSlateOwner->SelectedTeacherStyle)
			: FString(TEXT("Idle"));
		GMetaTeacherSimpleSlateStatusText->SetText(FText::FromString(
			GMetaTeacherSimpleSlateOwner.IsValid() && GMetaTeacherSimpleSlateOwner->bHasExplicitStyleSelection
				? FString::Printf(TEXT("Style: %s"), *Label)
				: Label));
	}
	if (GMetaTeacherSimpleSlateInputTextBox.IsValid())
	{
		GMetaTeacherSimpleSlateInputTextBox->SetEnabled(!bBusy);
	}
}

void SetSimpleSlateStatus(const FString&)
{
	if (GMetaTeacherSimpleSlateStatusText.IsValid())
	{
		const FString Label = GMetaTeacherSimpleSlateOwner.IsValid() && GMetaTeacherSimpleSlateOwner->bHasExplicitStyleSelection
			? GMetaTeacherSimpleSlateOwner->GetTeacherStyleDisplayName(GMetaTeacherSimpleSlateOwner->SelectedTeacherStyle)
			: FString(TEXT("Idle"));
		GMetaTeacherSimpleSlateStatusText->SetText(FText::FromString(
			GMetaTeacherSimpleSlateOwner.IsValid() && GMetaTeacherSimpleSlateOwner->bHasExplicitStyleSelection
				? FString::Printf(TEXT("Style: %s"), *Label)
				: Label));
	}
}

void SetSimpleSlateStyleLabel(const FString& Label)
{
	if (GMetaTeacherSimpleSlateStyleText.IsValid())
	{
		GMetaTeacherSimpleSlateStyleText->SetText(FText::FromString(Label));
	}
}

void SubmitSimpleSlateInput()
{
	if (!GMetaTeacherSimpleSlateOwner.IsValid() || !GMetaTeacherSimpleSlateInputTextBox.IsValid())
	{
		return;
	}

	const FString Text = GMetaTeacherSimpleSlateInputTextBox->GetText().ToString().TrimStartAndEnd();
	if (Text.IsEmpty())
	{
		return;
	}

	GMetaTeacherSimpleSlateInputTextBox->SetText(FText::GetEmpty());
	GMetaTeacherSimpleSlateOwner->SubmitUserText(Text);
}

TSharedRef<SButton> MakeSimpleSlateStyleButton(
	const FString& Label,
	const FString& StyleName,
	const FLinearColor& Color,
	TWeakObjectPtr<AMetaTeacherSimpleDialogueUIActor> OwnerWeak)
{
	return SNew(SButton)
	.ButtonColorAndOpacity(Color)
	.ContentPadding(FMargin(8.0f, 7.0f))
	.OnClicked_Lambda([OwnerWeak, StyleName]()
	{
		if (OwnerWeak.IsValid())
		{
			OwnerWeak->SelectTeacherStyle(StyleName);
		}
		return FReply::Handled();
	})
	[
		SNew(STextBlock)
		.Text(FText::FromString(Label))
		.Justification(ETextJustify::Center)
		.ColorAndOpacity(FSlateColor(FLinearColor::White))
		.Font(FCoreStyle::GetDefaultFontStyle(TEXT("Bold"), 12))
	];
}

TSharedRef<SWidget> BuildSimpleSlateOverlay(AMetaTeacherSimpleDialogueUIActor* Owner)
{
	TWeakObjectPtr<AMetaTeacherSimpleDialogueUIActor> OwnerWeak(Owner);
	return SNew(SOverlay)
	+ SOverlay::Slot()
	.HAlign(HAlign_Right)
	.VAlign(VAlign_Fill)
	.Padding(FMargin(0.0f, 126.0f, 28.0f, 30.0f))
	[
		SNew(SBox)
		.WidthOverride(420.0f)
		[
			SNew(SBorder)
			.BorderImage(FCoreStyle::Get().GetBrush(TEXT("WhiteBrush")))
			.BorderBackgroundColor(FLinearColor(0.018f, 0.020f, 0.024f, 0.82f))
			.Padding(FMargin(16.0f, 16.0f))
			[
				SNew(SVerticalBox)
				+ SVerticalBox::Slot()
				.FillHeight(1.0f)
				.Padding(FMargin(0.0f, 0.0f, 0.0f, 10.0f))
				[
					SAssignNew(GMetaTeacherSimpleSlateScrollBox, SScrollBox)
					+ SScrollBox::Slot()
					[
						SAssignNew(GMetaTeacherSimpleSlateMessageList, SVerticalBox)
					]
				]
				+ SVerticalBox::Slot()
				.AutoHeight()
				[
					SNew(SHorizontalBox)
					+ SHorizontalBox::Slot()
					.FillWidth(1.0f)
					.Padding(FMargin(0.0f, 0.0f, 8.0f, 0.0f))
					[
						SAssignNew(GMetaTeacherSimpleSlateInputTextBox, SEditableTextBox)
						.HintText(FText::FromString(TEXT("Ask something...")))
						.OnTextCommitted_Lambda([](const FText&, ETextCommit::Type CommitType)
						{
							if (CommitType == ETextCommit::OnEnter)
							{
								SubmitSimpleSlateInput();
							}
						})
					]
					+ SHorizontalBox::Slot()
					.AutoWidth()
					[
						SNew(SButton)
						.ButtonColorAndOpacity(FLinearColor(0.11f, 0.42f, 0.22f, 1.0f))
						.ContentPadding(FMargin(14.0f, 6.0f))
						.OnClicked_Lambda([]()
						{
							SubmitSimpleSlateInput();
							return FReply::Handled();
						})
						[
							SNew(STextBlock)
							.Text(FText::FromString(TEXT("Send")))
							.ColorAndOpacity(FSlateColor(FLinearColor::White))
						]
					]
				]
			]
		]
	]
	+ SOverlay::Slot()
	.HAlign(HAlign_Left)
	.VAlign(VAlign_Bottom)
	.Padding(FMargin(24.0f, 0.0f, 0.0f, 28.0f))
	[
		SNew(SBox)
		.WidthOverride(176.0f)
		[
			SNew(SBorder)
			.BorderImage(FCoreStyle::Get().GetBrush(TEXT("WhiteBrush")))
			.BorderBackgroundColor(FLinearColor(0.025f, 0.030f, 0.038f, 0.88f))
			.Padding(FMargin(12.0f, 10.0f))
			[
				SNew(SVerticalBox)
				+ SVerticalBox::Slot()
				.AutoHeight()
				[
					SNew(STextBlock)
					.Text(FText::FromString(TEXT("Teacher Style")))
					.ColorAndOpacity(FSlateColor(FLinearColor(0.93f, 0.95f, 0.98f, 1.0f)))
					.Font(FCoreStyle::GetDefaultFontStyle(TEXT("Bold"), 12))
				]
				+ SVerticalBox::Slot()
				.AutoHeight()
				.Padding(FMargin(0.0f, 3.0f, 0.0f, 8.0f))
				[
					SAssignNew(GMetaTeacherSimpleSlateStyleText, STextBlock)
					.Text(FText::FromString(Owner ? Owner->GetTeacherStyleDisplayName(Owner->SelectedTeacherStyle) : TEXT("Calm Explain")))
					.ColorAndOpacity(FSlateColor(FLinearColor(0.77f, 0.84f, 0.94f, 1.0f)))
				]
				+ SVerticalBox::Slot().AutoHeight().Padding(FMargin(0.0f, 0.0f, 0.0f, 7.0f))
				[
					MakeSimpleSlateStyleButton(TEXT("Calm"), TEXT("calm_explain"), FLinearColor(0.08f, 0.26f, 0.34f, 1.0f), OwnerWeak)
				]
				+ SVerticalBox::Slot().AutoHeight().Padding(FMargin(0.0f, 0.0f, 0.0f, 7.0f))
				[
					MakeSimpleSlateStyleButton(TEXT("Smile"), TEXT("encouraging_smile"), FLinearColor(0.10f, 0.36f, 0.20f, 1.0f), OwnerWeak)
				]
				+ SVerticalBox::Slot().AutoHeight().Padding(FMargin(0.0f, 0.0f, 0.0f, 7.0f))
				[
					MakeSimpleSlateStyleButton(TEXT("Question"), TEXT("questioning_prompt"), FLinearColor(0.26f, 0.20f, 0.46f, 1.0f), OwnerWeak)
				]
				+ SVerticalBox::Slot().AutoHeight().Padding(FMargin(0.0f, 0.0f, 0.0f, 7.0f))
				[
					MakeSimpleSlateStyleButton(TEXT("Serious"), TEXT("correction_serious"), FLinearColor(0.42f, 0.16f, 0.15f, 1.0f), OwnerWeak)
				]
				+ SVerticalBox::Slot().AutoHeight()
				[
					MakeSimpleSlateStyleButton(TEXT("Thinking"), TEXT("thinking_pause"), FLinearColor(0.24f, 0.27f, 0.32f, 1.0f), OwnerWeak)
				]
			]
		]
	]
	+ SOverlay::Slot()
	.HAlign(HAlign_Left)
	.VAlign(VAlign_Top)
	.Padding(FMargin(28.0f, 150.0f, 0.0f, 0.0f))
	[
		SAssignNew(GMetaTeacherSimpleSlateStatusText, STextBlock)
		.Text(FText::FromString(TEXT("Idle")))
		.ColorAndOpacity(FSlateColor(FLinearColor(0.72f, 0.92f, 1.0f, 1.0f)))
		.Font(FCoreStyle::GetDefaultFontStyle(TEXT("Bold"), 14))
	];
}
}

void UMetaTeacherSimpleDialogueWidget::InitializeForOwner(AMetaTeacherSimpleDialogueUIActor* InOwner)
{
	OwnerActor = InOwner;
	if (OwnerActor.IsValid())
	{
		SetActiveStyleLabel(OwnerActor->GetTeacherStyleDisplayName(OwnerActor->SelectedTeacherStyle));
	}
}

void UMetaTeacherSimpleDialogueWidget::NativeConstruct()
{
	Super::NativeConstruct();
	BuildWidgetTree();
}

void UMetaTeacherSimpleDialogueWidget::BuildWidgetTree()
{
	if (bTreeBuilt || !WidgetTree)
	{
		return;
	}
	bTreeBuilt = true;

	UCanvasPanel* Root = WidgetTree->ConstructWidget<UCanvasPanel>(UCanvasPanel::StaticClass(), TEXT("MetaTeacherSimpleRoot"));
	WidgetTree->RootWidget = Root;

	UBorder* ChatPanel = WidgetTree->ConstructWidget<UBorder>(UBorder::StaticClass(), TEXT("ChatPanel"));
	ChatPanel->SetBrushColor(FLinearColor(0.018f, 0.020f, 0.024f, 0.82f));
	ChatPanel->SetPadding(FMargin(16.0f, 16.0f));
	Root->AddChild(ChatPanel);
	if (UCanvasPanelSlot* ChatSlot = Cast<UCanvasPanelSlot>(ChatPanel->Slot))
	{
		ChatSlot->SetAnchors(FAnchors(1.0f, 0.0f, 1.0f, 1.0f));
		ChatSlot->SetAlignment(FVector2D(1.0f, 0.0f));
		ChatSlot->SetOffsets(FMargin(-28.0f, 126.0f, 420.0f, 30.0f));
	}

	UVerticalBox* ChatBox = WidgetTree->ConstructWidget<UVerticalBox>(UVerticalBox::StaticClass(), TEXT("ChatBox"));
	ChatPanel->SetContent(ChatBox);

	MessageScrollBox = WidgetTree->ConstructWidget<UScrollBox>(UScrollBox::StaticClass(), TEXT("MessageScrollBox"));
	ChatBox->AddChildToVerticalBox(MessageScrollBox);
	if (UVerticalBoxSlot* ScrollSlot = Cast<UVerticalBoxSlot>(MessageScrollBox->Slot))
	{
		ScrollSlot->SetSize(FSlateChildSize(ESlateSizeRule::Fill));
		ScrollSlot->SetPadding(FMargin(0.0f, 0.0f, 0.0f, 10.0f));
	}

	MessageList = WidgetTree->ConstructWidget<UVerticalBox>(UVerticalBox::StaticClass(), TEXT("MessageList"));
	MessageScrollBox->AddChild(MessageList);

	UHorizontalBox* InputRow = WidgetTree->ConstructWidget<UHorizontalBox>(UHorizontalBox::StaticClass(), TEXT("InputRow"));
	ChatBox->AddChildToVerticalBox(InputRow);
	if (UVerticalBoxSlot* InputRowSlot = Cast<UVerticalBoxSlot>(InputRow->Slot))
	{
		InputRowSlot->SetSize(FSlateChildSize(ESlateSizeRule::Automatic));
	}

	InputTextBox = WidgetTree->ConstructWidget<UEditableTextBox>(UEditableTextBox::StaticClass(), TEXT("InputTextBox"));
	InputTextBox->SetHintText(FText::FromString(TEXT("Ask something...")));
	InputTextBox->OnTextCommitted.AddDynamic(this, &UMetaTeacherSimpleDialogueWidget::HandleInputCommitted);
	InputRow->AddChildToHorizontalBox(InputTextBox);
	if (UHorizontalBoxSlot* InputSlot = Cast<UHorizontalBoxSlot>(InputTextBox->Slot))
	{
		InputSlot->SetSize(FSlateChildSize(ESlateSizeRule::Fill));
		InputSlot->SetPadding(FMargin(0.0f, 0.0f, 8.0f, 0.0f));
	}

	UButton* SendButton = WidgetTree->ConstructWidget<UButton>(UButton::StaticClass(), TEXT("SendButton"));
	SendButton->SetBackgroundColor(FLinearColor(0.11f, 0.42f, 0.22f, 1.0f));
	SendButton->OnClicked.AddDynamic(this, &UMetaTeacherSimpleDialogueWidget::HandleSendClicked);
	InputRow->AddChildToHorizontalBox(SendButton);
	if (UHorizontalBoxSlot* SendSlot = Cast<UHorizontalBoxSlot>(SendButton->Slot))
	{
		SendSlot->SetSize(FSlateChildSize(ESlateSizeRule::Automatic));
	}

	UTextBlock* SendText = WidgetTree->ConstructWidget<UTextBlock>(UTextBlock::StaticClass(), TEXT("SendText"));
	SendText->SetText(FText::FromString(TEXT("Send")));
	SendText->SetColorAndOpacity(FSlateColor(FLinearColor::White));
	SendText->SetJustification(ETextJustify::Center);
	SendButton->AddChild(SendText);

	UBorder* StylePanel = WidgetTree->ConstructWidget<UBorder>(UBorder::StaticClass(), TEXT("StylePanel"));
	StylePanel->SetBrushColor(FLinearColor(0.025f, 0.030f, 0.038f, 0.88f));
	StylePanel->SetPadding(FMargin(12.0f, 10.0f));
	Root->AddChild(StylePanel);
	if (UCanvasPanelSlot* StyleSlot = Cast<UCanvasPanelSlot>(StylePanel->Slot))
	{
		StyleSlot->SetAnchors(FAnchors(0.0f, 1.0f, 0.0f, 1.0f));
		StyleSlot->SetAlignment(FVector2D(0.0f, 1.0f));
		StyleSlot->SetOffsets(FMargin(24.0f, -28.0f, 176.0f, 246.0f));
	}

	UVerticalBox* StyleBox = WidgetTree->ConstructWidget<UVerticalBox>(UVerticalBox::StaticClass(), TEXT("StyleBox"));
	StylePanel->SetContent(StyleBox);

	UTextBlock* StyleTitle = WidgetTree->ConstructWidget<UTextBlock>(UTextBlock::StaticClass(), TEXT("StyleTitle"));
	StyleTitle->SetText(FText::FromString(TEXT("Teacher Style")));
	StyleTitle->SetColorAndOpacity(FSlateColor(FLinearColor(0.93f, 0.95f, 0.98f, 1.0f)));
	StyleBox->AddChildToVerticalBox(StyleTitle);

	StyleLabelText = WidgetTree->ConstructWidget<UTextBlock>(UTextBlock::StaticClass(), TEXT("ActiveStyleText"));
	StyleLabelText->SetText(FText::FromString(TEXT("Calm Explain")));
	StyleLabelText->SetColorAndOpacity(FSlateColor(FLinearColor(0.77f, 0.84f, 0.94f, 1.0f)));
	StyleBox->AddChildToVerticalBox(StyleLabelText);
	if (UVerticalBoxSlot* LabelSlot = Cast<UVerticalBoxSlot>(StyleLabelText->Slot))
	{
		LabelSlot->SetPadding(FMargin(0.0f, 3.0f, 0.0f, 8.0f));
	}

	UButton* CalmButton = AddStyleButton(StyleBox, TEXT("Calm"), FLinearColor(0.08f, 0.26f, 0.34f, 1.0f));
	UButton* SmileButton = AddStyleButton(StyleBox, TEXT("Smile"), FLinearColor(0.10f, 0.36f, 0.20f, 1.0f));
	UButton* QuestionButton = AddStyleButton(StyleBox, TEXT("Question"), FLinearColor(0.26f, 0.20f, 0.46f, 1.0f));
	UButton* SeriousButton = AddStyleButton(StyleBox, TEXT("Serious"), FLinearColor(0.42f, 0.16f, 0.15f, 1.0f));
	UButton* ThinkingButton = AddStyleButton(StyleBox, TEXT("Thinking"), FLinearColor(0.24f, 0.27f, 0.32f, 1.0f));
	CalmButton->OnClicked.AddDynamic(this, &UMetaTeacherSimpleDialogueWidget::HandleCalmClicked);
	SmileButton->OnClicked.AddDynamic(this, &UMetaTeacherSimpleDialogueWidget::HandleSmileClicked);
	QuestionButton->OnClicked.AddDynamic(this, &UMetaTeacherSimpleDialogueWidget::HandleQuestionClicked);
	SeriousButton->OnClicked.AddDynamic(this, &UMetaTeacherSimpleDialogueWidget::HandleSeriousClicked);
	ThinkingButton->OnClicked.AddDynamic(this, &UMetaTeacherSimpleDialogueWidget::HandleThinkingClicked);

	StatusText = WidgetTree->ConstructWidget<UTextBlock>(UTextBlock::StaticClass(), TEXT("StatusText"));
	StatusText->SetText(FText::FromString(TEXT("Idle")));
	StatusText->SetColorAndOpacity(FSlateColor(FLinearColor(0.72f, 0.92f, 1.0f, 1.0f)));
	Root->AddChild(StatusText);
	if (UCanvasPanelSlot* StatusSlot = Cast<UCanvasPanelSlot>(StatusText->Slot))
	{
		StatusSlot->SetAnchors(FAnchors(0.0f, 0.0f, 0.0f, 0.0f));
		StatusSlot->SetOffsets(FMargin(28.0f, 150.0f, 740.0f, 36.0f));
	}

	AddChatLine(TEXT("Teacher"), TEXT("Hello, I am ready. Ask me a question."));
}

UButton* UMetaTeacherSimpleDialogueWidget::AddStyleButton(UVerticalBox* Parent, const FString& Label, const FLinearColor& Color)
{
	UButton* Button = WidgetTree->ConstructWidget<UButton>(UButton::StaticClass(), *FString::Printf(TEXT("%sButton"), *Label));
	Button->SetBackgroundColor(Color);
	Parent->AddChildToVerticalBox(Button);
	if (UVerticalBoxSlot* ButtonSlot = Cast<UVerticalBoxSlot>(Button->Slot))
	{
		ButtonSlot->SetPadding(FMargin(0.0f, 0.0f, 0.0f, 7.0f));
	}

	UTextBlock* Text = WidgetTree->ConstructWidget<UTextBlock>(UTextBlock::StaticClass(), *FString::Printf(TEXT("%sText"), *Label));
	Text->SetText(FText::FromString(Label));
	Text->SetColorAndOpacity(FSlateColor(FLinearColor::White));
	Text->SetJustification(ETextJustify::Center);
	Button->AddChild(Text);
	return Button;
}

void UMetaTeacherSimpleDialogueWidget::AddChatLine(const FString& Speaker, const FString& Message)
{
	if (!MessageList || !WidgetTree)
	{
		return;
	}

	const bool bUser = Speaker.Equals(TEXT("You"), ESearchCase::IgnoreCase);
	const bool bSystem = Speaker.Equals(TEXT("System"), ESearchCase::IgnoreCase);
	const bool bPlan = Speaker.Equals(TEXT("Plan"), ESearchCase::IgnoreCase);
	UHorizontalBox* Row = WidgetTree->ConstructWidget<UHorizontalBox>(UHorizontalBox::StaticClass());
	MessageList->AddChildToVerticalBox(Row);
	if (UVerticalBoxSlot* RowSlot = Cast<UVerticalBoxSlot>(Row->Slot))
	{
		RowSlot->SetPadding(FMargin(0.0f, 0.0f, 0.0f, 10.0f));
	}

	if (bUser)
	{
		USizeBox* Spacer = WidgetTree->ConstructWidget<USizeBox>(USizeBox::StaticClass());
		Row->AddChildToHorizontalBox(Spacer);
		if (UHorizontalBoxSlot* SpacerSlot = Cast<UHorizontalBoxSlot>(Spacer->Slot))
		{
			SpacerSlot->SetSize(FSlateChildSize(ESlateSizeRule::Fill));
		}
	}

	UBorder* Bubble = WidgetTree->ConstructWidget<UBorder>(UBorder::StaticClass());
	Bubble->SetBrushColor(bUser
		? FLinearColor(0.26f, 0.69f, 0.46f, 0.98f)
		: (bSystem ? FLinearColor(0.35f, 0.40f, 0.48f, 0.92f)
			: (bPlan ? FLinearColor(0.18f, 0.24f, 0.32f, 0.96f) : FLinearColor(0.88f, 0.90f, 0.93f, 0.98f))));
	Bubble->SetPadding(FMargin(11.0f, 8.0f));
	Row->AddChildToHorizontalBox(Bubble);
	if (UHorizontalBoxSlot* BubbleSlot = Cast<UHorizontalBoxSlot>(Bubble->Slot))
	{
		BubbleSlot->SetSize(FSlateChildSize(ESlateSizeRule::Automatic));
	}

	UTextBlock* Text = WidgetTree->ConstructWidget<UTextBlock>(UTextBlock::StaticClass());
	Text->SetText(FText::FromString(Message));
	Text->SetAutoWrapText(true);
	Text->SetWrapTextAt(bPlan ? 330.0f : 285.0f);
	Text->SetColorAndOpacity(FSlateColor(bUser || bSystem || bPlan ? FLinearColor::White : FLinearColor(0.12f, 0.14f, 0.16f, 1.0f)));
	Bubble->SetContent(Text);

	if (!bUser)
	{
		USizeBox* Spacer = WidgetTree->ConstructWidget<USizeBox>(USizeBox::StaticClass());
		Row->AddChildToHorizontalBox(Spacer);
		if (UHorizontalBoxSlot* SpacerSlot = Cast<UHorizontalBoxSlot>(Spacer->Slot))
		{
			SpacerSlot->SetSize(FSlateChildSize(ESlateSizeRule::Fill));
		}
	}

	if (MessageScrollBox)
	{
		MessageScrollBox->ScrollToEnd();
	}
}

void UMetaTeacherSimpleDialogueWidget::SetActiveStyleLabel(const FString& Label)
{
	if (StyleLabelText)
	{
		StyleLabelText->SetText(FText::FromString(Label));
	}
}

void UMetaTeacherSimpleDialogueWidget::SetBusy(bool bBusy)
{
	if (StatusText)
	{
		StatusText->SetText(FText::FromString(OwnerActor.IsValid() && OwnerActor->bHasExplicitStyleSelection
			? FString::Printf(TEXT("Style: %s"), *OwnerActor->GetTeacherStyleDisplayName(OwnerActor->SelectedTeacherStyle))
			: FString(TEXT("Idle"))));
	}
	if (InputTextBox)
	{
		InputTextBox->SetIsEnabled(!bBusy);
	}
}

void UMetaTeacherSimpleDialogueWidget::SubmitCurrentInput()
{
	if (!InputTextBox || !OwnerActor.IsValid())
	{
		return;
	}

	const FString Text = InputTextBox->GetText().ToString().TrimStartAndEnd();
	if (Text.IsEmpty())
	{
		return;
	}

	InputTextBox->SetText(FText::GetEmpty());
	OwnerActor->SubmitUserText(Text);
}

void UMetaTeacherSimpleDialogueWidget::HandleSendClicked()
{
	SubmitCurrentInput();
}

void UMetaTeacherSimpleDialogueWidget::HandleInputCommitted(const FText& Text, ETextCommit::Type CommitMethod)
{
	if (CommitMethod == ETextCommit::OnEnter)
	{
		SubmitCurrentInput();
	}
}

void UMetaTeacherSimpleDialogueWidget::HandleCalmClicked()
{
	if (OwnerActor.IsValid()) { OwnerActor->SelectTeacherStyle(TEXT("calm_explain")); }
}

void UMetaTeacherSimpleDialogueWidget::HandleSmileClicked()
{
	if (OwnerActor.IsValid()) { OwnerActor->SelectTeacherStyle(TEXT("encouraging_smile")); }
}

void UMetaTeacherSimpleDialogueWidget::HandleQuestionClicked()
{
	if (OwnerActor.IsValid()) { OwnerActor->SelectTeacherStyle(TEXT("questioning_prompt")); }
}

void UMetaTeacherSimpleDialogueWidget::HandleSeriousClicked()
{
	if (OwnerActor.IsValid()) { OwnerActor->SelectTeacherStyle(TEXT("correction_serious")); }
}

void UMetaTeacherSimpleDialogueWidget::HandleThinkingClicked()
{
	if (OwnerActor.IsValid()) { OwnerActor->SelectTeacherStyle(TEXT("thinking_pause")); }
}

AMetaTeacherSimpleDialogueUIActor::AMetaTeacherSimpleDialogueUIActor()
{
	PrimaryActorTick.bCanEverTick = false;
	SetIsSpatiallyLoaded(false);
}

void AMetaTeacherSimpleDialogueUIActor::BeginPlay()
{
	Super::BeginPlay();
	UE_LOG(LogTemp, Warning, TEXT("[MetaTeacherSimpleDialogueUI] BeginPlay bShowOnBeginPlay=%s spatial=%s"),
		bShowOnBeginPlay ? TEXT("true") : TEXT("false"),
		GetIsSpatiallyLoaded() ? TEXT("true") : TEXT("false"));
	if (bShowOnBeginPlay)
	{
		ShowSimpleUI();
	}
}

void AMetaTeacherSimpleDialogueUIActor::EndPlay(const EEndPlayReason::Type EndPlayReason)
{
	HideSimpleUI();
	Super::EndPlay(EndPlayReason);
}

void AMetaTeacherSimpleDialogueUIActor::ShowSimpleUI()
{
	UWorld* CurrentWorld = GetWorld();
	if (!CurrentWorld || !CurrentWorld->GetGameViewport())
	{
		UE_LOG(LogTemp, Error, TEXT("[MetaTeacherSimpleDialogueUI] ShowSimpleUI failed: world or game viewport missing"));
		return;
	}

	if (!GMetaTeacherSimpleSlateRoot.IsValid())
	{
		GMetaTeacherSimpleSlateOwner = this;
		GMetaTeacherSimpleSlateRoot = BuildSimpleSlateOverlay(this);
		CurrentWorld->GetGameViewport()->AddViewportWidgetContent(GMetaTeacherSimpleSlateRoot.ToSharedRef(), 10000);
		AppendSimpleSlateLine(TEXT("Teacher"), TEXT("Hello, I am ready. Ask me a question."));
		UE_LOG(LogTemp, Warning, TEXT("[MetaTeacherSimpleDialogueUI] Slate overlay added to viewport z=10000"));
	}
	else
	{
		GMetaTeacherSimpleSlateOwner = this;
		UE_LOG(LogTemp, Warning, TEXT("[MetaTeacherSimpleDialogueUI] Slate overlay already exists"));
	}

	SetSimpleSlateStyleLabel(GetTeacherStyleDisplayName(SelectedTeacherStyle));
	SetSimpleSlateBusy(false);
	UpdateTokenStatus();

	if (APlayerController* PlayerController = UGameplayStatics::GetPlayerController(this, 0))
	{
		PlayerController->bShowMouseCursor = true;
		PlayerController->bEnableClickEvents = true;
		PlayerController->bEnableMouseOverEvents = true;
		FInputModeGameAndUI InputMode;
		InputMode.SetLockMouseToViewportBehavior(EMouseLockMode::DoNotLock);
		InputMode.SetHideCursorDuringCapture(false);
		PlayerController->SetInputMode(InputMode);
	}
	return;

	if (RuntimeWidget)
	{
		UE_LOG(LogTemp, Warning, TEXT("[MetaTeacherSimpleDialogueUI] ShowSimpleUI skipped: widget already exists"));
		return;
	}

	UWorld* World = GetWorld();
	if (!World || !World->GetGameViewport())
	{
		UE_LOG(LogTemp, Error, TEXT("[MetaTeacherSimpleDialogueUI] ShowSimpleUI failed: world or game viewport missing"));
		return;
	}

	RuntimeWidget = CreateWidget<UMetaTeacherSimpleDialogueWidget>(World, UMetaTeacherSimpleDialogueWidget::StaticClass());
	if (!RuntimeWidget)
	{
		UE_LOG(LogTemp, Error, TEXT("[MetaTeacherSimpleDialogueUI] ShowSimpleUI failed: CreateWidget returned null"));
		return;
	}

	RuntimeWidget->InitializeForOwner(this);
	RuntimeWidget->AddToViewport(10000);
	int32 ViewportWidth = 1920;
	int32 ViewportHeight = 1080;
	if (APlayerController* PlayerController = UGameplayStatics::GetPlayerController(this, 0))
	{
		PlayerController->GetViewportSize(ViewportWidth, ViewportHeight);
	}
	if (ViewportWidth <= 0 || ViewportHeight <= 0)
	{
		ViewportWidth = 1920;
		ViewportHeight = 1080;
	}
	RuntimeWidget->SetAnchorsInViewport(FAnchors(0.0f, 0.0f, 1.0f, 1.0f));
	RuntimeWidget->SetAlignmentInViewport(FVector2D(0.0f, 0.0f));
	RuntimeWidget->SetPositionInViewport(FVector2D::ZeroVector, false);
	RuntimeWidget->SetDesiredSizeInViewport(FVector2D(static_cast<float>(ViewportWidth), static_cast<float>(ViewportHeight)));
	RuntimeWidget->SetVisibility(ESlateVisibility::Visible);
	UE_LOG(LogTemp, Warning, TEXT("[MetaTeacherSimpleDialogueUI] Widget added to viewport z=10000 size=%dx%d"), ViewportWidth, ViewportHeight);
	UpdateTokenStatus();

	if (APlayerController* PlayerController = UGameplayStatics::GetPlayerController(this, 0))
	{
		PlayerController->bShowMouseCursor = true;
		PlayerController->bEnableClickEvents = true;
		PlayerController->bEnableMouseOverEvents = true;
		FInputModeGameAndUI InputMode;
		InputMode.SetLockMouseToViewportBehavior(EMouseLockMode::DoNotLock);
		InputMode.SetHideCursorDuringCapture(false);
		PlayerController->SetInputMode(InputMode);
	}
}

void AMetaTeacherSimpleDialogueUIActor::HideSimpleUI()
{
	if (UWorld* World = GetWorld())
	{
		if (World->GetGameViewport() && GMetaTeacherSimpleSlateRoot.IsValid())
		{
			World->GetGameViewport()->RemoveViewportWidgetContent(GMetaTeacherSimpleSlateRoot.ToSharedRef());
		}
	}
	GMetaTeacherSimpleSlateRoot.Reset();
	GMetaTeacherSimpleSlateMessageList.Reset();
	GMetaTeacherSimpleSlateScrollBox.Reset();
	GMetaTeacherSimpleSlateInputTextBox.Reset();
	GMetaTeacherSimpleSlateStyleText.Reset();
	GMetaTeacherSimpleSlateStatusText.Reset();
	GMetaTeacherSimpleSlateOwner.Reset();

	if (RuntimeWidget)
	{
		RuntimeWidget->RemoveFromParent();
		RuntimeWidget = nullptr;
	}
}

void AMetaTeacherSimpleDialogueUIActor::SubmitUserText(const FString& UserText)
{
	const FString TrimmedText = UserText.TrimStartAndEnd();
	if (TrimmedText.IsEmpty() || bWaitingForBackend)
	{
		return;
	}

	bWaitingForBackend = true;
	if (RuntimeWidget)
	{
		RuntimeWidget->AddChatLine(TEXT("You"), TrimmedText);
		RuntimeWidget->SetBusy(true);
	}
	AppendSimpleSlateLine(TEXT("You"), TrimmedText);
	SetSimpleSlateBusy(true);

	TSharedPtr<FJsonObject> Payload = MakeShared<FJsonObject>();
	Payload->SetStringField(TEXT("session_id"), SessionId);
	Payload->SetStringField(TEXT("user_text"), TrimmedText);
	Payload->SetStringField(TEXT("teacher_style"), SelectedTeacherStyle);
	Payload->SetStringField(TEXT("teacher_style_name"), SelectedTeacherStyle);
	FString Body;
	const TSharedRef<TJsonWriter<>> Writer = TJsonWriterFactory<>::Create(&Body);
	FJsonSerializer::Serialize(Payload.ToSharedRef(), Writer);

	const FString RequestUrl = BackendUrl;
	TWeakObjectPtr<AMetaTeacherSimpleDialogueUIActor> WeakThis(this);
	Async(EAsyncExecution::Thread, [WeakThis, RequestUrl, Body]()
	{
		const FMetaTeacherSimpleHttpResult Result = RequestSimpleLocalBySocket(TEXT("POST"), RequestUrl, Body, 360.0);
		AsyncTask(ENamedThreads::GameThread, [WeakThis, Result]()
		{
			if (WeakThis.IsValid())
			{
				WeakThis->HandleChatResponseContent(Result.bWasSuccessful, Result.ResponseCode, Result.Content, Result.ErrorMessage);
			}
		});
	});
}

void AMetaTeacherSimpleDialogueUIActor::SelectTeacherStyle(const FString& StyleName)
{
	SelectedTeacherStyle = StyleName;
	bHasExplicitStyleSelection = true;
	if (RuntimeWidget)
	{
		RuntimeWidget->SetActiveStyleLabel(GetTeacherStyleDisplayName(SelectedTeacherStyle));
	}
	SetSimpleSlateStyleLabel(GetTeacherStyleDisplayName(SelectedTeacherStyle));
	AppendSimpleSlateLine(TEXT("System"), FString::Printf(TEXT("Style selected: %s"), *GetTeacherStyleDisplayName(SelectedTeacherStyle)));
	SetSimpleSlateStatus(FString::Printf(TEXT("Style selected: %s"), *GetTeacherStyleDisplayName(SelectedTeacherStyle)));
	SendStyleSelectionRequest();
}

void AMetaTeacherSimpleDialogueUIActor::SendStyleSelectionRequest()
{
	TSharedPtr<FJsonObject> Payload = MakeShared<FJsonObject>();
	Payload->SetStringField(TEXT("session_id"), SessionId);
	Payload->SetStringField(TEXT("teacher_style"), SelectedTeacherStyle);
	Payload->SetStringField(TEXT("teacher_style_name"), SelectedTeacherStyle);
	FString Body;
	const TSharedRef<TJsonWriter<>> Writer = TJsonWriterFactory<>::Create(&Body);
	FJsonSerializer::Serialize(Payload.ToSharedRef(), Writer);

	const FString RequestUrl = StyleSelectUrl;
	TWeakObjectPtr<AMetaTeacherSimpleDialogueUIActor> WeakThis(this);
	Async(EAsyncExecution::Thread, [WeakThis, RequestUrl, Body]()
	{
		const FMetaTeacherSimpleHttpResult Result = RequestSimpleLocalBySocket(TEXT("POST"), RequestUrl, Body, 30.0);
		AsyncTask(ENamedThreads::GameThread, [WeakThis, Result]()
		{
			if (!WeakThis.IsValid())
			{
				return;
			}

			if (!Result.bWasSuccessful)
			{
				SetSimpleSlateStatus(FString::Printf(TEXT("Style sync unavailable; using local style: %s"),
					*WeakThis->GetTeacherStyleDisplayName(WeakThis->SelectedTeacherStyle)));
				UE_LOG(LogTemp, Warning, TEXT("[MetaTeacherSimpleDialogueUI] Style is local only: %s"), *Result.ErrorMessage);
				return;
			}

			TSharedPtr<FJsonObject> JsonObject;
			const TSharedRef<TJsonReader<>> Reader = TJsonReaderFactory<>::Create(Result.Content);
			if (FJsonSerializer::Deserialize(Reader, JsonObject) && JsonObject.IsValid())
			{
				const FString Label = JsonStringField(JsonObject, TEXT("teacher_style_label"));
				if (!Label.IsEmpty())
				{
					SetSimpleSlateStatus(FString::Printf(TEXT("Style synced: %s"), *Label));
					UE_LOG(LogTemp, Display, TEXT("[MetaTeacherSimpleDialogueUI] Backend style synced: %s"), *Label);
				}
			}
		});
	});
}

void AMetaTeacherSimpleDialogueUIActor::HandleChatResponseContent(
	bool bWasSuccessful,
	int32 ResponseCode,
	const FString& Content,
	const FString& ErrorMessage)
{
	bWaitingForBackend = false;
	if (RuntimeWidget)
	{
		RuntimeWidget->SetBusy(false);
	}
	SetSimpleSlateBusy(false);

	if (!bWasSuccessful)
	{
		SetSimpleSlateStatus(TEXT("Backend error"));
		AppendSystemLine(FString::Printf(TEXT("Backend error HTTP %d: %s"), ResponseCode, ErrorMessage.IsEmpty() ? TEXT("<empty response>") : *ErrorMessage));
		return;
	}

	TSharedPtr<FJsonObject> JsonObject;
	const TSharedRef<TJsonReader<>> Reader = TJsonReaderFactory<>::Create(Content);
	if (!FJsonSerializer::Deserialize(Reader, JsonObject) || !JsonObject.IsValid())
	{
		SetSimpleSlateStatus(TEXT("Backend returned invalid JSON"));
		AppendSystemLine(FString::Printf(TEXT("Backend returned invalid JSON. HTTP %d: %s"), ResponseCode, *Content.Left(180)));
		return;
	}

	double NumberValue = 0.0;
	if (JsonObject->TryGetNumberField(TEXT("total_tokens"), NumberValue))
	{
		TotalTokens = static_cast<int32>(NumberValue);
	}
	if (JsonObject->TryGetNumberField(TEXT("last_tokens"), NumberValue))
	{
		LastTokens = static_cast<int32>(NumberValue);
	}
	UpdateTokenStatus();

	FString ReplyText = JsonStringField(JsonObject, TEXT("reply_text"));
	if (ReplyText.IsEmpty())
	{
		ReplyText = JsonStringField(JsonObject, TEXT("response"));
	}
	if (RuntimeWidget)
	{
		RuntimeWidget->AddChatLine(TEXT("Teacher"), ReplyText.IsEmpty() ? TEXT("<empty teacher reply>") : ReplyText);
	}
	AppendSimpleSlateLine(TEXT("Teacher"), ReplyText.IsEmpty() ? TEXT("<empty teacher reply>") : ReplyText);

	const FString AutoStylePlanMessage = BuildAutoStylePlanMessage(JsonObject);
	if (!AutoStylePlanMessage.IsEmpty())
	{
		if (RuntimeWidget)
		{
			RuntimeWidget->AddChatLine(TEXT("Plan"), AutoStylePlanMessage);
		}
		AppendSimpleSlateLine(TEXT("Plan"), AutoStylePlanMessage);
	}

	const TArray<TSharedPtr<FJsonValue>>* SystemMessages = nullptr;
	if (JsonObject->TryGetArrayField(TEXT("system_messages"), SystemMessages))
	{
		for (const TSharedPtr<FJsonValue>& Item : *SystemMessages)
		{
			if (Item.IsValid())
			{
				const FString Message = Item->AsString();
				if (!Message.IsEmpty())
				{
					UE_LOG(LogTemp, Display, TEXT("[MetaTeacherSimpleDialogueUI] Backend system message: %s"), *Message);
				}
			}
		}
	}

	const FString SafeValuePath = JsonStringField(JsonObject, TEXT("safevalue_json_path"));
	if (bPlayReturnedSafeValue && !SafeValuePath.IsEmpty())
	{
		TryTriggerSafeValueExpression(SafeValuePath);
	}

	const FString WavPath = JsonStringField(JsonObject, TEXT("wav_path"));
	if (bPlayReturnedWav && !WavPath.IsEmpty())
	{
		TryPlayWav(WavPath);
	}
}

void AMetaTeacherSimpleDialogueUIActor::UpdateTokenStatus()
{
	if (RuntimeWidget)
	{
		RuntimeWidget->SetActiveStyleLabel(GetTeacherStyleDisplayName(SelectedTeacherStyle));
	}
	SetSimpleSlateStyleLabel(GetTeacherStyleDisplayName(SelectedTeacherStyle));
	if (GMetaTeacherSimpleSlateStatusText.IsValid() && !bWaitingForBackend)
	{
		GMetaTeacherSimpleSlateStatusText->SetText(FText::FromString(
			bHasExplicitStyleSelection
				? FString::Printf(TEXT("Style: %s"), *GetTeacherStyleDisplayName(SelectedTeacherStyle))
				: FString(TEXT("Idle"))));
	}
}

bool AMetaTeacherSimpleDialogueUIActor::TryTriggerSafeValueExpression(const FString& JsonPath)
{
	UWorld* World = GetWorld();
	if (!World || JsonPath.IsEmpty())
	{
		return false;
	}

	AMetaTeacherSafeControlRigValueOverlayPlayer* Player = nullptr;
	for (TActorIterator<AMetaTeacherSafeControlRigValueOverlayPlayer> It(World); It; ++It)
	{
		if (IsValid(*It))
		{
			Player = *It;
			break;
		}
	}

	if (!Player && bSpawnSafeValuePlayerIfMissing)
	{
		Player = World->SpawnActor<AMetaTeacherSafeControlRigValueOverlayPlayer>();
		if (Player)
		{
			Player->bAutoLoadAndPlayOnBeginPlay = false;
			Player->TargetActorNameContains = TargetTeacherActorNameContains;
		}
	}

	if (!Player)
	{
		SetSimpleSlateStatus(TEXT("Facial motion player not found"));
		AppendSystemLine(TEXT("SafeValue player was not found in the level."));
		return false;
	}

	Player->StopAndReset();
	Player->JsonPath = JsonPath;
	Player->TargetActorNameContains = TargetTeacherActorNameContains;
	Player->bLoop = false;
	Player->bBlockMouthAndJawControls = false;
	Player->GlobalValueScale = 1.0f;
	if (!Player->ReloadAndPlay())
	{
		SetSimpleSlateStatus(TEXT("Facial motion playback failed"));
		AppendSystemLine(FString::Printf(TEXT("Could not play SafeValue JSON: %s"), *JsonPath));
		return false;
	}

	SetSimpleSlateStatus(FString::Printf(TEXT("Playing facial motion: %s"), *FPaths::GetCleanFilename(JsonPath)));
	AppendSystemLine(FString::Printf(TEXT("Expression playing: %s"), *FPaths::GetCleanFilename(JsonPath)));
	return true;
}

bool AMetaTeacherSimpleDialogueUIActor::TryPlayWav(const FString& WavPath)
{
	FString Error;
	if (!PlaySimpleLocalPcmWav2D(this, WavPath, Error))
	{
		SetSimpleSlateStatus(TEXT("Audio playback failed"));
		AppendSystemLine(FString::Printf(TEXT("WAV playback failed: %s"), *Error));
		return false;
	}

	SetSimpleSlateStatus(FString::Printf(TEXT("Playing audio: %s"), *FPaths::GetCleanFilename(WavPath)));
	AppendSystemLine(FString::Printf(TEXT("Audio playing: %s"), *FPaths::GetCleanFilename(WavPath)));
	return true;
}

void AMetaTeacherSimpleDialogueUIActor::AppendSystemLine(const FString& Message)
{
	if (RuntimeWidget)
	{
		UE_LOG(LogTemp, Display, TEXT("[MetaTeacherSimpleDialogueUI] System: %s"), *Message);
	}
	else
	{
		UE_LOG(LogTemp, Display, TEXT("[MetaTeacherSimpleDialogueUI] System: %s"), *Message);
	}
}

FString AMetaTeacherSimpleDialogueUIActor::GetTeacherStyleDisplayName(const FString& StyleName) const
{
	if (StyleName.Equals(TEXT("encouraging_smile"), ESearchCase::IgnoreCase))
	{
		return TEXT("Encouraging Smile");
	}
	if (StyleName.Equals(TEXT("questioning_prompt"), ESearchCase::IgnoreCase))
	{
		return TEXT("Questioning Prompt");
	}
	if (StyleName.Equals(TEXT("correction_serious"), ESearchCase::IgnoreCase))
	{
		return TEXT("Correction Serious");
	}
	if (StyleName.Equals(TEXT("thinking_pause"), ESearchCase::IgnoreCase))
	{
		return TEXT("Thinking Pause");
	}
	return TEXT("Calm Explain");
}
