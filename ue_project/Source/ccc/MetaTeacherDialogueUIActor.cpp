#include "MetaTeacherDialogueUIActor.h"

#include "MetaTeacherSafeControlRigValueOverlayPlayer.h"
#include "TeacherBehaviorPlayerComponent.h"

#include "Audio.h"
#include "Components/AudioComponent.h"
#include "Engine/Engine.h"
#include "Engine/GameViewportClient.h"
#include "EngineUtils.h"
#include "Framework/Application/SlateApplication.h"
#include "GameFramework/PlayerController.h"
#include "HttpModule.h"
#include "IPAddress.h"
#include "Interfaces/IHttpResponse.h"
#include "Kismet/GameplayStatics.h"
#include "Misc/FileHelper.h"
#include "Misc/ScopeExit.h"
#include "Sound/SoundWaveProcedural.h"
#include "SocketSubsystem.h"
#include "Sockets.h"
#include "UObject/UnrealType.h"
#include "Serialization/JsonReader.h"
#include "Serialization/JsonSerializer.h"
#include "Async/Async.h"
#include "Brushes/SlateRoundedBoxBrush.h"
#include "Styling/CoreStyle.h"
#include "Widgets/Input/SButton.h"
#include "Widgets/Input/SEditableTextBox.h"
#include "Widgets/Layout/SBorder.h"
#include "Widgets/Layout/SBox.h"
#include "Widgets/SOverlay.h"
#include "Widgets/Layout/SScrollBox.h"
#include "Widgets/Layout/SSpacer.h"
#include "Widgets/SBoxPanel.h"
#include "Widgets/Text/STextBlock.h"

namespace
{
TWeakObjectPtr<UAudioComponent> GMetaTeacherRuntimeAudioComponent;

struct FMetaTeacherDirectHttpResult
{
	bool bWasSuccessful = false;
	int32 ResponseCode = 0;
	FString Content;
	FString ErrorMessage;
};

bool ParseMetaTeacherLocalUrl(const FString& Url, FString& OutHost, int32& OutPort, FString& OutPath, FString& OutError)
{
	FString Remainder = Url;
	if (!Remainder.RemoveFromStart(TEXT("http://"), ESearchCase::IgnoreCase))
	{
		OutError = TEXT("Only http:// local backend URLs are supported by direct socket mode.");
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
		OutError = FString::Printf(TEXT("Direct socket mode only supports 127.0.0.1 local URLs, got %s"), *Url);
		return false;
	}

	return true;
}

FMetaTeacherDirectHttpResult RequestLocalBySocket(
	const FString& Verb,
	const FString& Url,
	const FString& Body,
	double ResponseTimeoutSec)
{
	FMetaTeacherDirectHttpResult Result;

	FString Host;
	int32 Port = 0;
	FString Path;
	if (!ParseMetaTeacherLocalUrl(Url, Host, Port, Path, Result.ErrorMessage))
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
		Result.ErrorMessage = FString::Printf(TEXT("Invalid local backend address: %s"), *Host);
		return Result;
	}

	FSocket* Socket = SocketSubsystem->CreateSocket(NAME_Stream, TEXT("MetaTeacherDialogueBackend"), Address->GetProtocolType());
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
	Socket->SetReceiveBufferSize(256 * 1024, ActualReceiveBufferSize);

	if (!Socket->Connect(*Address))
	{
		Result.ErrorMessage = FString::Printf(TEXT("Failed to connect to %s:%d"), *Host, Port);
		return Result;
	}

	FTCHARToUTF8 BodyUtf8(*Body);
	const int32 BodyByteCount = BodyUtf8.Length();
	FString Header;
	if (Verb.Equals(TEXT("GET"), ESearchCase::IgnoreCase))
	{
		Header = FString::Printf(
			TEXT("GET %s HTTP/1.1\r\nHost: %s:%d\r\nAccept: application/json\r\nConnection: close\r\n\r\n"),
			*Path,
			*Host,
			Port);
	}
	else
	{
		Header = FString::Printf(
			TEXT("%s %s HTTP/1.1\r\nHost: %s:%d\r\nContent-Type: application/json; charset=utf-8\r\nAccept: application/json\r\nConnection: close\r\nContent-Length: %d\r\n\r\n"),
			*Verb,
			*Path,
			*Host,
			Port,
			BodyByteCount);
	}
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

	auto TryGetExpectedResponseByteCount = [](const TArray<uint8>& Bytes, int32& OutExpectedBytes) -> bool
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
	};

	TArray<uint8> ResponseBytes;
	uint8 Buffer[4096];
	const double StartTime = FPlatformTime::Seconds();
	const double DeadlineTime = StartTime + FMath::Max(1.0, ResponseTimeoutSec);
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
			break;
		}
		ResponseBytes.Append(Buffer, BytesRead);

		int32 ExpectedBytes = 0;
		if (TryGetExpectedResponseByteCount(ResponseBytes, ExpectedBytes)
			&& ResponseBytes.Num() >= ExpectedBytes)
		{
			break;
		}
	}

	if (ResponseBytes.IsEmpty())
	{
		Result.ErrorMessage = TEXT("Local backend returned an empty TCP response.");
		return Result;
	}

	ResponseBytes.Add(0);
	const FString RawResponse = UTF8_TO_TCHAR(reinterpret_cast<const ANSICHAR*>(ResponseBytes.GetData()));

	FString HeaderText;
	FString BodyText;
	if (RawResponse.Split(TEXT("\r\n\r\n"), &HeaderText, &BodyText))
	{
	}
	else if (RawResponse.Split(TEXT("\n\n"), &HeaderText, &BodyText))
	{
	}
	else
	{
		Result.ErrorMessage = FString::Printf(TEXT("Could not find HTTP header/body separator: %s"), *RawResponse.Left(160));
		return Result;
	}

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

	Result.Content = BodyText;
	Result.bWasSuccessful = Result.ResponseCode >= 200 && Result.ResponseCode < 300;
	if (!Result.bWasSuccessful)
	{
		Result.ErrorMessage = FString::Printf(TEXT("Local backend HTTP %d"), Result.ResponseCode);
	}
	return Result;
}

FMetaTeacherDirectHttpResult PostLocalJsonBySocket(const FString& Url, const FString& Body)
{
	return RequestLocalBySocket(TEXT("POST"), Url, Body, 300.0);
}

FMetaTeacherDirectHttpResult GetLocalJsonBySocket(const FString& Url)
{
	return RequestLocalBySocket(TEXT("GET"), Url, TEXT(""), 20.0);
}

bool PlayLocalPcmWav2D(const UObject* WorldContextObject, const FString& WavPath, FString& OutError)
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

	if (GMetaTeacherRuntimeAudioComponent.IsValid())
	{
		GMetaTeacherRuntimeAudioComponent->Stop();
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
	GMetaTeacherRuntimeAudioComponent = AudioComponent;
	UE_LOG(
		LogTemp,
		Log,
		TEXT("[MetaTeacherRuntimeAudio] Playing %s rate=%d channels=%d duration=%.2fs bytes=%u"),
		*WavPath,
		SampleRate,
		NumChannels,
		SoundWave->Duration,
		WaveInfo.SampleDataSize);
	return true;
}
}

AMetaTeacherDialogueUIActor::AMetaTeacherDialogueUIActor()
{
	PrimaryActorTick.bCanEverTick = false;
}

void AMetaTeacherDialogueUIActor::BeginPlay()
{
	Super::BeginPlay();

	if (bShowOnBeginPlay)
	{
		ShowDialogueRetryCount = 0;
		ShowDialogueUI();
		GetWorldTimerManager().SetTimer(
			ShowDialogueRetryTimerHandle,
			this,
			&AMetaTeacherDialogueUIActor::RetryShowDialogueUI,
			0.25f,
			true,
			0.25f);
	}

	StartStyleStatusPolling();
}

void AMetaTeacherDialogueUIActor::EndPlay(const EEndPlayReason::Type EndPlayReason)
{
	GetWorldTimerManager().ClearTimer(ShowDialogueRetryTimerHandle);
	StopStyleStatusPolling();
	HideDialogueUI();
	Super::EndPlay(EndPlayReason);
}

void AMetaTeacherDialogueUIActor::ShowDialogueUI()
{
	if (RootWidget.IsValid())
	{
		return;
	}

	if (!GEngine || !GEngine->GameViewport)
	{
		UE_LOG(LogTemp, Warning, TEXT("[MetaTeacherDialogueUI] GameViewport is not ready; UI show will retry."));
		return;
	}

	RootWidget = BuildDialogueWidget();
	GEngine->GameViewport->AddViewportWidgetContent(RootWidget.ToSharedRef(), 1000);
	UE_LOG(LogTemp, Log, TEXT("[MetaTeacherDialogueUI] Dialogue UI added to GameViewport."));

	if (APlayerController* PlayerController = GetWorld() ? GetWorld()->GetFirstPlayerController() : nullptr)
	{
		PlayerController->bShowMouseCursor = true;
		FInputModeGameAndUI InputMode;
		InputMode.SetWidgetToFocus(RootWidget);
		InputMode.SetLockMouseToViewportBehavior(EMouseLockMode::DoNotLock);
		PlayerController->SetInputMode(InputMode);
	}

	UpdateTokenText();

	if (bShowDemoMessagesOnBeginPlay)
	{
		AppendMessage(TEXT("Teacher"), TEXT("Hello, I am ready. Ask me a question."));
		AppendMessage(TEXT("You"), TEXT("Please introduce today's topic."));
		AppendMessage(TEXT("Teacher"), TEXT("Sure. I will answer, generate speech, and drive the MetaHuman performance."));
	}
}

void AMetaTeacherDialogueUIActor::RetryShowDialogueUI()
{
	if (!bShowOnBeginPlay || RootWidget.IsValid())
	{
		GetWorldTimerManager().ClearTimer(ShowDialogueRetryTimerHandle);
		return;
	}

	if (ShowDialogueRetryCount >= 40)
	{
		UE_LOG(LogTemp, Warning, TEXT("[MetaTeacherDialogueUI] Failed to show dialogue UI after retries."));
		GetWorldTimerManager().ClearTimer(ShowDialogueRetryTimerHandle);
		return;
	}

	++ShowDialogueRetryCount;
	ShowDialogueUI();
}

void AMetaTeacherDialogueUIActor::HideDialogueUI()
{
	if (RootWidget.IsValid() && GEngine && GEngine->GameViewport)
	{
		GEngine->GameViewport->RemoveViewportWidgetContent(RootWidget.ToSharedRef());
	}

	RootWidget.Reset();
	MessageList.Reset();
	MessageScrollBox.Reset();
	InputTextBox.Reset();
	TotalTokensText.Reset();
	LastTokensText.Reset();
	StyleStatusText.Reset();
	PanelBrush.Reset();
	InputBrush.Reset();
	StylePanelBrush.Reset();
	UserBubbleBrush.Reset();
	TeacherBubbleBrush.Reset();
	SystemBubbleBrush.Reset();
	TokenHudBrush.Reset();
	bWaitingForBackend = false;
}

TSharedRef<SWidget> AMetaTeacherDialogueUIActor::BuildDialogueWidget()
{
	PanelBrush = MakeShared<FSlateRoundedBoxBrush>(
		FLinearColor(0.025f, 0.027f, 0.032f, 0.82f),
		18.0f,
		FLinearColor(1.0f, 1.0f, 1.0f, 0.12f),
		1.0f);
	InputBrush = MakeShared<FSlateRoundedBoxBrush>(
		FLinearColor(0.010f, 0.012f, 0.016f, 0.92f),
		13.0f,
		FLinearColor(1.0f, 1.0f, 1.0f, 0.14f),
		1.0f);
	StylePanelBrush = MakeShared<FSlateRoundedBoxBrush>(
		FLinearColor(0.022f, 0.026f, 0.033f, 0.84f),
		14.0f,
		FLinearColor(1.0f, 1.0f, 1.0f, 0.12f),
		1.0f);
	UserBubbleBrush = MakeShared<FSlateRoundedBoxBrush>(
		FLinearColor(0.16f, 0.62f, 0.30f, 0.94f),
		14.0f);
	TeacherBubbleBrush = MakeShared<FSlateRoundedBoxBrush>(
		FLinearColor(0.86f, 0.88f, 0.90f, 0.95f),
		14.0f);
	SystemBubbleBrush = MakeShared<FSlateRoundedBoxBrush>(
		FLinearColor(0.12f, 0.14f, 0.18f, 0.88f),
		12.0f);
	TokenHudBrush = MakeShared<FSlateRoundedBoxBrush>(
		FLinearColor(0.0f, 0.0f, 0.0f, 0.46f),
		10.0f);

	return SNew(SOverlay)
		+ SOverlay::Slot()
		.HAlign(HAlign_Left)
		.VAlign(VAlign_Top)
		.Padding(FMargin(28.0f, 20.0f, 0.0f, 0.0f))
		[
			SNew(SBorder)
			.BorderImage(TokenHudBrush.Get())
			.Padding(FMargin(16.0f, 9.0f))
			[
				SNew(SHorizontalBox)
				+ SHorizontalBox::Slot()
				.AutoWidth()
				.Padding(FMargin(0.0f, 0.0f, 18.0f, 0.0f))
				[
					SNew(STextBlock)
					.Text(FText::FromString(TEXT("MetaTeacher AI")))
					.ColorAndOpacity(FSlateColor(FLinearColor(0.96f, 0.98f, 1.0f, 1.0f)))
					.Font(FCoreStyle::GetDefaultFontStyle("Bold", 13))
				]
				+ SHorizontalBox::Slot()
				.AutoWidth()
				.Padding(FMargin(0.0f, 0.0f, 14.0f, 0.0f))
				[
					SAssignNew(TotalTokensText, STextBlock)
					.ColorAndOpacity(FSlateColor(FLinearColor(0.90f, 0.93f, 0.98f, 0.86f)))
					.Font(FCoreStyle::GetDefaultFontStyle("Regular", 11))
				]
				+ SHorizontalBox::Slot()
				.AutoWidth()
				[
					SAssignNew(LastTokensText, STextBlock)
					.ColorAndOpacity(FSlateColor(FLinearColor(0.90f, 0.93f, 0.98f, 0.86f)))
					.Font(FCoreStyle::GetDefaultFontStyle("Regular", 11))
				]
			]
		]
		+ SOverlay::Slot()
		.HAlign(HAlign_Left)
		.VAlign(VAlign_Bottom)
		.Padding(FMargin(28.0f, 0.0f, 0.0f, 34.0f))
		[
			BuildStyleSelectorWidget()
		]
		+ SOverlay::Slot()
		.HAlign(HAlign_Right)
		.VAlign(VAlign_Fill)
		[
			SNew(SBox)
			.WidthOverride(PanelWidth)
			.Padding(FMargin(0.0f, 44.0f, 34.0f, 34.0f))
			[
				SNew(SBorder)
				.BorderImage(PanelBrush.Get())
				.Padding(FMargin(18.0f, 18.0f))
				[
					SNew(SVerticalBox)
					+ SVerticalBox::Slot()
					.FillHeight(1.0f)
					.Padding(FMargin(0.0f, 0.0f, 0.0f, 12.0f))
					[
						SAssignNew(MessageScrollBox, SScrollBox)
						+ SScrollBox::Slot()
						[
							SAssignNew(MessageList, SVerticalBox)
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
							SNew(SBorder)
							.BorderImage(InputBrush.Get())
							.Padding(FMargin(12.0f, 5.0f))
							[
								SAssignNew(InputTextBox, SEditableTextBox)
								.HintText(FText::FromString(TEXT("Ask something...")))
								.MinDesiredWidth(260.0f)
								.BackgroundColor(FLinearColor::Transparent)
								.ForegroundColor(FLinearColor(0.96f, 0.98f, 1.0f, 1.0f))
								.OnTextCommitted_Lambda([this](const FText& Text, ETextCommit::Type CommitType)
								{
									if (CommitType == ETextCommit::OnEnter)
									{
										SendCurrentInput();
									}
								})
							]
						]
						+ SHorizontalBox::Slot()
						.AutoWidth()
						[
							SNew(SButton)
							.Text(FText::FromString(TEXT("Send")))
							.ButtonColorAndOpacity(FLinearColor(0.18f, 0.58f, 0.30f, 0.92f))
							.OnClicked_Lambda([this]()
							{
								SendCurrentInput();
								return FReply::Handled();
							})
						]
					]
				]
			]
		]
		+ SOverlay::Slot()
		.HAlign(HAlign_Right)
		.VAlign(VAlign_Top)
		.Padding(FMargin(0.0f, 20.0f, 22.0f, 0.0f))
		[
			SNew(SButton)
			.Text(FText::FromString(TEXT("X")))
			.ButtonColorAndOpacity(FLinearColor(0.0f, 0.0f, 0.0f, 0.36f))
			.OnClicked_Lambda([this]()
			{
				HideDialogueUI();
				return FReply::Handled();
			})
		];
}

TSharedRef<SWidget> AMetaTeacherDialogueUIActor::BuildStyleSelectorWidget()
{
	struct FTeacherStyleButton
	{
		const TCHAR* Id;
		const TCHAR* Label;
	};

	static const FTeacherStyleButton Styles[] = {
		{ TEXT("calm_explain"), TEXT("Calm") },
		{ TEXT("encouraging_smile"), TEXT("Smile") },
		{ TEXT("questioning_prompt"), TEXT("Question") },
		{ TEXT("correction_serious"), TEXT("Serious") },
		{ TEXT("thinking_pause"), TEXT("Thinking") },
	};

	TSharedRef<SVerticalBox> Buttons = SNew(SVerticalBox);
	for (const FTeacherStyleButton& Style : Styles)
	{
		const FString StyleName(Style.Id);
		Buttons->AddSlot()
		.AutoHeight()
		.Padding(FMargin(0.0f, 3.0f))
		[
			SNew(SButton)
			.ContentPadding(FMargin(12.0f, 7.0f))
			.ButtonColorAndOpacity_Lambda([this, StyleName]()
			{
				return GetTeacherStyleButtonColor(StyleName);
			})
			.OnClicked_Lambda([this, StyleName]()
			{
				SelectTeacherStyle(StyleName);
				return FReply::Handled();
			})
			[
				SNew(STextBlock)
				.Text(FText::FromString(FString(Style.Label)))
				.ColorAndOpacity(FSlateColor(FLinearColor(0.96f, 0.98f, 1.0f, 1.0f)))
				.Font(FCoreStyle::GetDefaultFontStyle("Bold", 12))
			]
		];
	}

	return SNew(SBox)
		.WidthOverride(176.0f)
		[
			SNew(SBorder)
			.BorderImage(StylePanelBrush.Get())
			.Padding(FMargin(13.0f, 11.0f))
			[
				SNew(SVerticalBox)
				+ SVerticalBox::Slot()
				.AutoHeight()
				.Padding(FMargin(0.0f, 0.0f, 0.0f, 7.0f))
				[
					SNew(STextBlock)
					.Text(FText::FromString(TEXT("Teacher Style")))
					.ColorAndOpacity(FSlateColor(FLinearColor(0.90f, 0.93f, 0.98f, 0.92f)))
					.Font(FCoreStyle::GetDefaultFontStyle("Bold", 12))
				]
				+ SVerticalBox::Slot()
				.AutoHeight()
				.Padding(FMargin(0.0f, 0.0f, 0.0f, 7.0f))
				[
					SAssignNew(StyleStatusText, STextBlock)
					.Text(FText::FromString(GetTeacherStyleDisplayName(SelectedTeacherStyle)))
					.ColorAndOpacity(FSlateColor(FLinearColor(0.74f, 0.82f, 0.95f, 0.96f)))
					.Font(FCoreStyle::GetDefaultFontStyle("Regular", 11))
				]
				+ SVerticalBox::Slot()
				.AutoHeight()
				[
					Buttons
				]
			]
		];
}

void AMetaTeacherDialogueUIActor::AppendMessage(const FString& Speaker, const FString& Message)
{
	if (!MessageList.IsValid())
	{
		return;
	}

	const bool bIsUser = Speaker.Equals(TEXT("You"), ESearchCase::IgnoreCase) || Speaker.Equals(TEXT("User"), ESearchCase::IgnoreCase);
	const bool bIsTeacher = Speaker.Equals(TEXT("Teacher"), ESearchCase::IgnoreCase) || Speaker.Equals(TEXT("Assistant"), ESearchCase::IgnoreCase);
	const FSlateBrush* BubbleBrush = bIsUser ? UserBubbleBrush.Get() : (bIsTeacher ? TeacherBubbleBrush.Get() : SystemBubbleBrush.Get());
	const FLinearColor TextColor = bIsTeacher
		? FLinearColor(0.035f, 0.040f, 0.048f, 1.0f)
		: FLinearColor(0.96f, 0.98f, 1.0f, 1.0f);
	const EHorizontalAlignment BubbleAlignment = bIsUser ? HAlign_Right : HAlign_Left;
	const FMargin RowPadding = bIsUser ? FMargin(52.0f, 0.0f, 0.0f, 11.0f) : FMargin(0.0f, 0.0f, 52.0f, 11.0f);

	MessageList->AddSlot()
	.AutoHeight()
	.Padding(RowPadding)
	[
		SNew(SHorizontalBox)
		+ SHorizontalBox::Slot()
		.HAlign(BubbleAlignment)
		.FillWidth(1.0f)
		[
			SNew(SBox)
			.MaxDesiredWidth(PanelWidth - 92.0f)
			[
				SNew(SBorder)
				.BorderImage(BubbleBrush)
				.Padding(FMargin(12.0f, 9.0f))
				[
					SNew(STextBlock)
					.Text(FText::FromString(Message))
					.AutoWrapText(true)
					.ColorAndOpacity(FSlateColor(TextColor))
					.Font(FCoreStyle::GetDefaultFontStyle("Regular", 14))
				]
			]
		]
	];

	if (MessageScrollBox.IsValid())
	{
		MessageScrollBox->ScrollToEnd();
	}
}

void AMetaTeacherDialogueUIActor::SendCurrentInput()
{
	if (!InputTextBox.IsValid() || bWaitingForBackend)
	{
		return;
	}

	const FString UserText = InputTextBox->GetText().ToString().TrimStartAndEnd();
	if (UserText.IsEmpty())
	{
		return;
	}

	InputTextBox->SetText(FText::GetEmpty());
	SubmitUserText(UserText);
}

void AMetaTeacherDialogueUIActor::SubmitUserText(const FString& UserText)
{
	AppendMessage(TEXT("You"), UserText);
	SendChatRequest(UserText);
}

void AMetaTeacherDialogueUIActor::SendChatRequest(const FString& UserText)
{
	bWaitingForBackend = true;

	TSharedRef<FJsonObject> Payload = MakeShared<FJsonObject>();
	Payload->SetStringField(TEXT("session_id"), SessionId);
	Payload->SetStringField(TEXT("user_text"), UserText);
	Payload->SetStringField(TEXT("teacher_style"), SelectedTeacherStyle);
	Payload->SetStringField(TEXT("teacher_style_name"), SelectedTeacherStyle);
	Payload->SetStringField(TEXT("teacher_style_label"), GetTeacherStyleDisplayName(SelectedTeacherStyle));

	FString Body;
	const TSharedRef<TJsonWriter<>> Writer = TJsonWriterFactory<>::Create(&Body);
	FJsonSerializer::Serialize(Payload, Writer);

	FHttpModule& HttpModule = FHttpModule::Get();
	if (bBypassProxyForLocalBackend
		&& (BackendUrl.Contains(TEXT("127.0.0.1")) || BackendUrl.Contains(TEXT("localhost"))))
	{
		HttpModule.SetProxyAddress(TEXT(""));
	}

	TSharedRef<IHttpRequest, ESPMode::ThreadSafe> Request = HttpModule.CreateRequest();
	Request->SetURL(BackendUrl);
	Request->SetVerb(TEXT("POST"));
	Request->SetHeader(TEXT("Content-Type"), TEXT("application/json"));
	Request->SetHeader(TEXT("Accept"), TEXT("application/json"));
	Request->SetContentAsString(Body);
	Request->OnProcessRequestComplete().BindUObject(this, &AMetaTeacherDialogueUIActor::HandleChatResponse);

	if (bUseDirectSocketForLocalBackend
		&& (BackendUrl.Contains(TEXT("127.0.0.1")) || BackendUrl.Contains(TEXT("localhost"))))
	{
		SendChatRequestViaDirectSocket(BackendUrl, Body);
		return;
	}

	Request->ProcessRequest();
}

void AMetaTeacherDialogueUIActor::SendChatRequestViaDirectSocket(const FString& Url, const FString& Body)
{
	TWeakObjectPtr<AMetaTeacherDialogueUIActor> WeakThis(this);
	Async(EAsyncExecution::ThreadPool, [WeakThis, Url, Body]()
	{
		const FMetaTeacherDirectHttpResult Result = PostLocalJsonBySocket(Url, Body);
		AsyncTask(ENamedThreads::GameThread, [WeakThis, Result]()
		{
			if (WeakThis.IsValid())
			{
				WeakThis->HandleChatResponseContent(
					Result.bWasSuccessful,
					Result.ResponseCode,
					Result.Content,
					Result.ErrorMessage);
			}
		});
	});
}

void AMetaTeacherDialogueUIActor::SelectTeacherStyle(const FString& StyleName)
{
	if (StyleName.IsEmpty() || SelectedTeacherStyle.Equals(StyleName, ESearchCase::IgnoreCase))
	{
		return;
	}

	SelectedTeacherStyle = StyleName;
	UpdateStyleStatusText();
	AppendMessage(TEXT("System"), FString::Printf(TEXT("Teacher style: %s"), *GetTeacherStyleDisplayName(SelectedTeacherStyle)));
	SendStyleSelectionRequest(SelectedTeacherStyle);
}

void AMetaTeacherDialogueUIActor::SendStyleSelectionRequest(const FString& StyleName)
{
	if (!bSendStyleSelectionToBackend || StyleSelectUrl.IsEmpty())
	{
		return;
	}

	TSharedRef<FJsonObject> Payload = MakeShared<FJsonObject>();
	Payload->SetStringField(TEXT("session_id"), SessionId);
	Payload->SetStringField(TEXT("teacher_style"), StyleName);
	Payload->SetStringField(TEXT("teacher_style_name"), StyleName);
	Payload->SetStringField(TEXT("teacher_style_label"), GetTeacherStyleDisplayName(StyleName));

	FString Body;
	const TSharedRef<TJsonWriter<>> Writer = TJsonWriterFactory<>::Create(&Body);
	FJsonSerializer::Serialize(Payload, Writer);

	TWeakObjectPtr<AMetaTeacherDialogueUIActor> WeakThis(this);
	Async(EAsyncExecution::ThreadPool, [WeakThis, Url = StyleSelectUrl, Body]()
	{
		const FMetaTeacherDirectHttpResult Result = PostLocalJsonBySocket(Url, Body);
		AsyncTask(ENamedThreads::GameThread, [WeakThis, Result]()
		{
			if (!WeakThis.IsValid() || Result.bWasSuccessful)
			{
				return;
			}
			WeakThis->AppendMessage(TEXT("System"), TEXT("Style selector is local only until backend /style/select is available."));
		});
	});
}

void AMetaTeacherDialogueUIActor::UpdateStyleStatusText()
{
	if (StyleStatusText.IsValid())
	{
		StyleStatusText->SetText(FText::FromString(GetTeacherStyleDisplayName(SelectedTeacherStyle)));
	}
}

FString AMetaTeacherDialogueUIActor::GetTeacherStyleDisplayName(const FString& StyleName) const
{
	if (StyleName.Equals(TEXT("calm_explain"), ESearchCase::IgnoreCase))
	{
		return TEXT("Calm Explain");
	}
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
	return StyleName;
}

FLinearColor AMetaTeacherDialogueUIActor::GetTeacherStyleButtonColor(const FString& StyleName) const
{
	if (SelectedTeacherStyle.Equals(StyleName, ESearchCase::IgnoreCase))
	{
		return FLinearColor(0.18f, 0.50f, 0.82f, 0.96f);
	}
	return FLinearColor(0.10f, 0.12f, 0.16f, 0.84f);
}

void AMetaTeacherDialogueUIActor::StartStyleStatusPolling()
{
	if (!bPollStyleStatus || !GetWorld())
	{
		return;
	}

	GetWorld()->GetTimerManager().SetTimer(
		StyleStatusPollTimerHandle,
		this,
		&AMetaTeacherDialogueUIActor::PollStyleStatus,
		FMath::Max(5.0f, StyleStatusPollIntervalSec),
		true,
		FMath::Max(2.0f, StyleStatusPollIntervalSec));
}

void AMetaTeacherDialogueUIActor::StopStyleStatusPolling()
{
	if (GetWorld())
	{
		GetWorld()->GetTimerManager().ClearTimer(StyleStatusPollTimerHandle);
	}
	bStyleStatusRequestInFlight = false;
}

void AMetaTeacherDialogueUIActor::PollStyleStatus()
{
	if (!bPollStyleStatus || bStyleStatusRequestInFlight || bWaitingForBackend || StyleStatusUrl.IsEmpty())
	{
		return;
	}

	bStyleStatusRequestInFlight = true;
	SendStyleStatusRequestViaDirectSocket(StyleStatusUrl);
}

void AMetaTeacherDialogueUIActor::SendStyleStatusRequestViaDirectSocket(const FString& Url)
{
	TWeakObjectPtr<AMetaTeacherDialogueUIActor> WeakThis(this);
	Async(EAsyncExecution::ThreadPool, [WeakThis, Url]()
	{
		const FMetaTeacherDirectHttpResult Result = GetLocalJsonBySocket(Url);
		AsyncTask(ENamedThreads::GameThread, [WeakThis, Result]()
		{
			if (WeakThis.IsValid())
			{
				WeakThis->HandleStyleStatusResponseContent(Result.bWasSuccessful, Result.ResponseCode, Result.Content);
			}
		});
	});
}

void AMetaTeacherDialogueUIActor::HandleChatResponse(FHttpRequestPtr Request, FHttpResponsePtr Response, bool bWasSuccessful)
{
	if (!bWasSuccessful || !Response.IsValid())
	{
		HandleChatResponseContent(false, 0, TEXT(""), TEXT("Python backend request failed."));
	}
	else
	{
		HandleChatResponseContent(
			true,
			Response->GetResponseCode(),
			Response->GetContentAsString(),
			TEXT(""));
	}
}

void AMetaTeacherDialogueUIActor::HandleChatResponseContent(bool bWasSuccessful, int32 ResponseCode, const FString& Content, const FString& ErrorMessage)
{
	bWaitingForBackend = false;

	if (!bWasSuccessful)
	{
		if (TryTriggerPlaybackFromBehaviorPlanFile(ErrorMessage))
		{
			return;
		}

		if (bUseMockReplyWhenBackendFails)
		{
			AppendMessage(
				TEXT("Teacher"),
				FString::Printf(TEXT("Backend is not reachable yet. %s"), ErrorMessage.IsEmpty() ? TEXT("") : *ErrorMessage));
			return;
		}

		AppendMessage(TEXT("System"), ErrorMessage.IsEmpty() ? TEXT("Python backend request failed.") : ErrorMessage);
		return;
	}

	if (ResponseCode < 200 || ResponseCode >= 300)
	{
		if (TryTriggerPlaybackFromBehaviorPlanFile(FString::Printf(TEXT("HTTP %d"), ResponseCode)))
		{
			return;
		}

		AppendMessage(
			TEXT("System"),
			FString::Printf(TEXT("Backend HTTP %d: %s"), ResponseCode, *Content.Left(300)));
		return;
	}

	TSharedPtr<FJsonObject> JsonObject;
	const TSharedRef<TJsonReader<>> Reader = TJsonReaderFactory<>::Create(Content);
	if (!FJsonSerializer::Deserialize(Reader, JsonObject) || !JsonObject.IsValid())
	{
		if (TryTriggerPlaybackFromBehaviorPlanFile(TEXT("invalid JSON response")))
		{
			return;
		}

		FString Preview = Content.Left(300).Replace(TEXT("\r"), TEXT(" ")).Replace(TEXT("\n"), TEXT(" "));
		if (Preview.IsEmpty())
		{
			Preview = TEXT("<empty response>");
		}
		AppendMessage(
			TEXT("System"),
			FString::Printf(TEXT("Backend returned invalid JSON. HTTP %d: %s"), ResponseCode, *Preview));
		return;
	}

	FString ReplyText;
	if (!JsonObject->TryGetStringField(TEXT("reply_text"), ReplyText))
	{
		ReplyText = Content;
	}

	UpdateTokensFromResponse(JsonObject);

	const TArray<TSharedPtr<FJsonValue>>* SystemMessages = nullptr;
	if (JsonObject->TryGetArrayField(TEXT("system_messages"), SystemMessages) && SystemMessages)
	{
		for (const TSharedPtr<FJsonValue>& MessageValue : *SystemMessages)
		{
			FString SystemMessage;
			if (MessageValue.IsValid() && MessageValue->TryGetString(SystemMessage) && !SystemMessage.IsEmpty())
			{
				AppendMessage(TEXT("System"), SystemMessage);
			}
		}
	}

	AppendMessage(TEXT("Teacher"), ReplyText);

	FString ResponseTeacherStyle;
	if (JsonObject->TryGetStringField(TEXT("teacher_style"), ResponseTeacherStyle) && !ResponseTeacherStyle.IsEmpty())
	{
		SelectedTeacherStyle = ResponseTeacherStyle;
		UpdateStyleStatusText();
	}

	FString BehaviorPlanPath = TeacherBehaviorPlanPath;
	FString ResponseBehaviorPlanPath;
	if (JsonObject->TryGetStringField(TEXT("teacher_behavior_plan_path"), ResponseBehaviorPlanPath) && !ResponseBehaviorPlanPath.IsEmpty())
	{
		BehaviorPlanPath = ResponseBehaviorPlanPath;
	}

	FString SafeValueJsonPath;
	bool bStartedSafeValueExpression = false;
	if (bUseSafeValueExpressionFromBackend
		&& JsonObject->TryGetStringField(TEXT("safevalue_json_path"), SafeValueJsonPath)
		&& !SafeValueJsonPath.IsEmpty())
	{
		bStartedSafeValueExpression = TryTriggerSafeValueExpression(SafeValueJsonPath);
	}

	FString WavPath;
	if (JsonObject->TryGetStringField(TEXT("wav_path"), WavPath) && !WavPath.IsEmpty())
	{
		AppendMessage(TEXT("System"), FString::Printf(TEXT("wav_path: %s"), *WavPath));
		TryTriggerTeacherPlayback(WavPath, BehaviorPlanPath, !bStartedSafeValueExpression);
	}

	FString CurvePath;
	if (JsonObject->TryGetStringField(TEXT("curve_json_path"), CurvePath) && !CurvePath.IsEmpty())
	{
		AppendMessage(TEXT("System"), FString::Printf(TEXT("curve_json_path: %s"), *CurvePath));
	}
}

void AMetaTeacherDialogueUIActor::HandleStyleStatusResponseContent(bool bWasSuccessful, int32 ResponseCode, const FString& Content)
{
	bStyleStatusRequestInFlight = false;
	if (!bWasSuccessful || ResponseCode < 200 || ResponseCode >= 300)
	{
		return;
	}

	TSharedPtr<FJsonObject> JsonObject;
	const TSharedRef<TJsonReader<>> Reader = TJsonReaderFactory<>::Create(Content);
	if (!FJsonSerializer::Deserialize(Reader, JsonObject) || !JsonObject.IsValid())
	{
		return;
	}

	double RevisionValue = 0.0;
	if (!JsonObject->TryGetNumberField(TEXT("style_revision"), RevisionValue))
	{
		return;
	}

	const int32 Revision = FMath::Max(0, FMath::RoundToInt(RevisionValue));
	if (LastSeenStyleRevision == INDEX_NONE)
	{
		LastSeenStyleRevision = Revision;
		return;
	}
	if (Revision <= LastSeenStyleRevision)
	{
		return;
	}

	LastSeenStyleRevision = Revision;
	FString Notice;
	if (!JsonObject->TryGetStringField(TEXT("style_notice"), Notice) || Notice.IsEmpty())
	{
		Notice = TEXT("已切换到新教师风格。");
	}
	AppendMessage(TEXT("System"), Notice);
}

void AMetaTeacherDialogueUIActor::UpdateTokenText()
{
	if (TotalTokensText.IsValid())
	{
		TotalTokensText->SetText(FText::FromString(FString::Printf(TEXT("Total Tokens: %d"), TotalTokens)));
	}

	if (LastTokensText.IsValid())
	{
		LastTokensText->SetText(FText::FromString(FString::Printf(TEXT("Last: %d"), LastTokens)));
	}
}

void AMetaTeacherDialogueUIActor::UpdateTokensFromResponse(const TSharedPtr<FJsonObject>& JsonObject)
{
	if (!JsonObject.IsValid())
	{
		return;
	}

	auto ReadIntField = [](const TSharedPtr<FJsonObject>& Source, const TCHAR* FieldName, int32& OutValue) -> bool
	{
		double NumberValue = 0.0;
		if (Source.IsValid() && Source->TryGetNumberField(FieldName, NumberValue))
		{
			OutValue = FMath::Max(0, FMath::RoundToInt(NumberValue));
			return true;
		}
		return false;
	};

	int32 NewLastTokens = LastTokens;
	if (ReadIntField(JsonObject, TEXT("last_tokens"), NewLastTokens)
		|| ReadIntField(JsonObject, TEXT("tokens_used"), NewLastTokens)
		|| ReadIntField(JsonObject, TEXT("last_token_count"), NewLastTokens))
	{
		LastTokens = NewLastTokens;
	}

	int32 NewTotalTokens = TotalTokens;
	if (ReadIntField(JsonObject, TEXT("total_tokens"), NewTotalTokens)
		|| ReadIntField(JsonObject, TEXT("cumulative_tokens"), NewTotalTokens)
		|| ReadIntField(JsonObject, TEXT("token_total"), NewTotalTokens))
	{
		TotalTokens = NewTotalTokens;
	}
	else if (LastTokens > 0)
	{
		TotalTokens += LastTokens;
	}

	const TSharedPtr<FJsonObject>* UsageObject = nullptr;
	if (JsonObject->TryGetObjectField(TEXT("usage"), UsageObject) && UsageObject && UsageObject->IsValid())
	{
		int32 UsageLastTokens = LastTokens;
		if (ReadIntField(*UsageObject, TEXT("total_tokens"), UsageLastTokens)
			|| ReadIntField(*UsageObject, TEXT("completion_tokens"), UsageLastTokens)
			|| ReadIntField(*UsageObject, TEXT("tokens_used"), UsageLastTokens))
		{
			LastTokens = UsageLastTokens;
			TotalTokens += UsageLastTokens;
		}
	}

	UpdateTokenText();
}

void AMetaTeacherDialogueUIActor::TryTriggerTeacherPlayback(
	const FString& WavPath,
	const FString& BehaviorPlanPath,
	bool bAllowBehaviorPlan)
{
	if (!bAutoTriggerTeacherPlayback)
	{
		return;
	}

	AActor* TeacherActor = FindTeacherActorForPlayback();
	if (!TeacherActor)
	{
		AppendMessage(TEXT("System"), TEXT("Could not find BP_teacher actor for A2F playback."));
		return;
	}

	const bool bSetPath = SetTeacherWavPath(TeacherActor, WavPath);
	FString DirectAudioError;
	const bool bPlayedDirectAudio = PlayLocalPcmWav2D(this, WavPath, DirectAudioError);
	const bool bCalledPlayback = bPlayedDirectAudio || CallTeacherPlaybackFunction(TeacherActor);
	const bool bStartedBehavior = bAllowBehaviorPlan
		? TriggerTeacherBehaviorPlan(TeacherActor, BehaviorPlanPath)
		: false;

	if (bSetPath && bCalledPlayback)
	{
		AppendMessage(
			TEXT("System"),
			bPlayedDirectAudio
				? TEXT("Direct WAV playback triggered.")
				: TEXT("Teacher Blueprint playback triggered."));
	}
	else if (!bSetPath)
	{
		AppendMessage(TEXT("System"), FString::Printf(TEXT("Found %s, but could not set %s."), *TeacherActor->GetName(), *WavPathPropertyName));
	}
	else
	{
		AppendMessage(
			TEXT("System"),
			FString::Printf(
				TEXT("Set wav path on %s, but playback failed: %s"),
				*TeacherActor->GetName(),
				DirectAudioError.IsEmpty() ? *PlaybackFunctionName : *DirectAudioError));
	}

	if (bStartedBehavior)
	{
		AppendMessage(TEXT("System"), TEXT("Teacher behavior plan triggered."));
	}
	else if (bAutoTriggerTeacherBehaviorPlan && bAllowBehaviorPlan)
	{
		AppendMessage(TEXT("System"), FString::Printf(TEXT("Could not trigger teacher behavior plan: %s"), *BehaviorPlanPath));
	}
}

bool AMetaTeacherDialogueUIActor::TryTriggerPlaybackFromBehaviorPlanFile(const FString& Reason)
{
	FString PlanText;
	if (!FFileHelper::LoadFileToString(PlanText, *TeacherBehaviorPlanPath) || PlanText.IsEmpty())
	{
		return false;
	}

	TSharedPtr<FJsonObject> PlanObject;
	const TSharedRef<TJsonReader<>> Reader = TJsonReaderFactory<>::Create(PlanText);
	if (!FJsonSerializer::Deserialize(Reader, PlanObject) || !PlanObject.IsValid())
	{
		return false;
	}

	FString WavPath;
	FString SafeValueJsonPath;
	PlanObject->TryGetStringField(TEXT("wav_path"), WavPath);
	PlanObject->TryGetStringField(TEXT("safevalue_json_path"), SafeValueJsonPath);

	if (WavPath.IsEmpty() && SafeValueJsonPath.IsEmpty())
	{
		return false;
	}

	AppendMessage(
		TEXT("System"),
		FString::Printf(
			TEXT("Backend response was lost (%s); recovered playback from teacher_behavior_plan.json."),
			Reason.IsEmpty() ? TEXT("unknown") : *Reason));

	bool bStartedSafeValueExpression = false;
	if (bUseSafeValueExpressionFromBackend && !SafeValueJsonPath.IsEmpty())
	{
		bStartedSafeValueExpression = TryTriggerSafeValueExpression(SafeValueJsonPath);
	}

	if (!WavPath.IsEmpty())
	{
		AppendMessage(TEXT("System"), FString::Printf(TEXT("wav_path: %s"), *WavPath));
		TryTriggerTeacherPlayback(WavPath, TeacherBehaviorPlanPath, !bStartedSafeValueExpression);
	}

	return true;
}

bool AMetaTeacherDialogueUIActor::TryTriggerSafeValueExpression(const FString& JsonPath)
{
	if (!GetWorld() || JsonPath.IsEmpty())
	{
		return false;
	}

	for (TActorIterator<AMetaTeacherSafeControlRigValueOverlayPlayer> It(GetWorld()); It; ++It)
	{
		AMetaTeacherSafeControlRigValueOverlayPlayer* Player = *It;
		if (!IsValid(Player))
		{
			continue;
		}

		Player->StopAndReset();
		Player->JsonPath = JsonPath;
		Player->bLoop = false;
		Player->bBlockMouthAndJawControls = false;
		Player->GlobalValueScale = 1.0f;
		if (Player->ReloadAndPlay())
		{
			AppendMessage(
				TEXT("System"),
				FString::Printf(
					TEXT("Expression: %s / SafeValue core31"),
					*GetTeacherStyleDisplayName(SelectedTeacherStyle)));
			return true;
		}

		AppendMessage(TEXT("System"), FString::Printf(TEXT("Could not load SafeValue expression: %s"), *JsonPath));
		return false;
	}

	AppendMessage(TEXT("System"), TEXT("SafeValue expression player was not found in the level."));
	return false;
}

AActor* AMetaTeacherDialogueUIActor::FindTeacherActorForPlayback() const
{
	UWorld* World = GetWorld();
	if (!World)
	{
		return nullptr;
	}

	auto IsActorCandidate = [this](AActor* Actor) -> bool
	{
		if (!Actor || Actor == this || !Actor->GetClass())
		{
			return false;
		}

		const FString Needle = TargetTeacherActorNameContains.TrimStartAndEnd();
		if (Needle.IsEmpty())
		{
			return true;
		}

		if (Actor->GetName().Contains(Needle) || Actor->GetClass()->GetName().Contains(Needle))
		{
			return true;
		}

#if WITH_EDITOR
		if (Actor->GetActorLabel().Contains(Needle))
		{
			return true;
		}
#endif

		return false;
	};

	auto HasPlaybackSurface = [this](AActor* Actor) -> bool
	{
		if (!Actor || !Actor->GetClass())
		{
			return false;
		}

		return Actor->GetClass()->FindPropertyByName(FName(*WavPathPropertyName)) != nullptr
			|| Actor->GetClass()->FindPropertyByName(FName(TEXT("PathToWav"))) != nullptr
			|| Actor->GetClass()->FindFunctionByName(FName(*PlaybackFunctionName)) != nullptr
			|| Actor->GetClass()->FindFunctionByName(FName(TEXT("TriggerSpeechReady"))) != nullptr;
	};

	for (TActorIterator<AActor> It(World); It; ++It)
	{
		AActor* Actor = *It;
		if (IsActorCandidate(Actor) && HasPlaybackSurface(Actor))
		{
			return Actor;
		}
	}

	for (TActorIterator<AActor> It(World); It; ++It)
	{
		AActor* Actor = *It;
		if (HasPlaybackSurface(Actor))
		{
			return Actor;
		}
	}

	return nullptr;
}

bool AMetaTeacherDialogueUIActor::SetTeacherWavPath(AActor* TeacherActor, const FString& WavPath) const
{
	if (!TeacherActor || !TeacherActor->GetClass())
	{
		return false;
	}

	TArray<FName> CandidatePropertyNames;
	CandidatePropertyNames.Add(FName(*WavPathPropertyName));
	CandidatePropertyNames.Add(FName(TEXT("PathToWav")));
	CandidatePropertyNames.Add(FName(TEXT("Path To Wav")));
	CandidatePropertyNames.Add(FName(TEXT("Path_To_Wav")));

	for (const FName PropertyName : CandidatePropertyNames)
	{
		if (FStrProperty* StringProperty = FindFProperty<FStrProperty>(TeacherActor->GetClass(), PropertyName))
		{
			StringProperty->SetPropertyValue_InContainer(TeacherActor, WavPath);
			return true;
		}
	}

	return false;
}

bool AMetaTeacherDialogueUIActor::CallTeacherPlaybackFunction(AActor* TeacherActor) const
{
	if (!TeacherActor || !TeacherActor->GetClass())
	{
		return false;
	}

	TArray<FName> CandidateFunctionNames;
	CandidateFunctionNames.Add(FName(*PlaybackFunctionName));
	CandidateFunctionNames.Add(FName(TEXT("TriggerSpeechReady")));
	CandidateFunctionNames.Add(FName(TEXT("StartA2FPlayback2")));

	for (const FName FunctionName : CandidateFunctionNames)
	{
		if (UFunction* Function = TeacherActor->FindFunction(FunctionName))
		{
			if (Function->NumParms == 0)
			{
				TeacherActor->ProcessEvent(Function, nullptr);
				return true;
			}
		}
	}

	return false;
}

bool AMetaTeacherDialogueUIActor::TriggerTeacherBehaviorPlan(AActor* TeacherActor, const FString& BehaviorPlanPath) const
{
	if (!bAutoTriggerTeacherBehaviorPlan || !TeacherActor)
	{
		return false;
	}

	const FString PlanPath = BehaviorPlanPath.IsEmpty() ? TeacherBehaviorPlanPath : BehaviorPlanPath;
	if (PlanPath.IsEmpty())
	{
		return false;
	}

	TArray<UTeacherBehaviorPlayerComponent*> BehaviorComponents;
	TeacherActor->GetComponents<UTeacherBehaviorPlayerComponent>(BehaviorComponents);
	bool bTriggeredAny = false;
	for (UTeacherBehaviorPlayerComponent* Component : BehaviorComponents)
	{
		if (!IsValid(Component))
		{
			continue;
		}

		Component->DefaultBehaviorPlanPath = PlanPath;
		Component->bAutoLoadDefaultPlanOnBeginPlay = true;
		Component->bAutoReloadAndPlayOnPlanFileChange = true;
		Component->bDriveFaceAnimInstanceVariables = true;
		if (Component->LoadBehaviorPlanFromFile(PlanPath))
		{
			Component->StartBehaviorPlan();
			bTriggeredAny = true;
		}
	}

	return bTriggeredAny;
}
