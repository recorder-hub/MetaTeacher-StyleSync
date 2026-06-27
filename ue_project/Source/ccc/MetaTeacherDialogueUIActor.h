#pragma once

#include "CoreMinimal.h"
#include "GameFramework/Actor.h"
#include "HttpFwd.h"
#include "TimerManager.h"
#include "Widgets/SWidget.h"
#include "MetaTeacherDialogueUIActor.generated.h"

class SEditableTextBox;
class SScrollBox;
class STextBlock;
class SVerticalBox;
class FJsonObject;
struct FSlateRoundedBoxBrush;

UCLASS()
class CCC_API AMetaTeacherDialogueUIActor : public AActor
{
	GENERATED_BODY()

public:
	AMetaTeacherDialogueUIActor();

	virtual void BeginPlay() override;
	virtual void EndPlay(const EEndPlayReason::Type EndPlayReason) override;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "MetaTeacher Dialogue")
	bool bShowOnBeginPlay = true;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "MetaTeacher Dialogue")
	FString BackendUrl = TEXT("http://127.0.0.1:8000/chat");

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "MetaTeacher Dialogue")
	FString SessionId = TEXT("default");

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "MetaTeacher Dialogue")
	float PanelWidth = 420.0f;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "MetaTeacher Dialogue")
	bool bShowDemoMessagesOnBeginPlay = true;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "MetaTeacher Dialogue")
	bool bUseMockReplyWhenBackendFails = true;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "MetaTeacher Dialogue")
	bool bBypassProxyForLocalBackend = true;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "MetaTeacher Dialogue")
	bool bUseDirectSocketForLocalBackend = true;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "MetaTeacher Dialogue|Style")
	bool bPollStyleStatus = true;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "MetaTeacher Dialogue|Style")
	FString StyleStatusUrl = TEXT("http://127.0.0.1:8000/style/current");

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "MetaTeacher Dialogue|Style")
	FString StyleSelectUrl = TEXT("http://127.0.0.1:8000/style/select");

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "MetaTeacher Dialogue|Style", meta = (ClampMin = "0.2", ClampMax = "10.0"))
	float StyleStatusPollIntervalSec = 5.0f;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "MetaTeacher Dialogue|Style")
	bool bSendStyleSelectionToBackend = true;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "MetaTeacher Dialogue|Playback")
	bool bAutoTriggerTeacherPlayback = true;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "MetaTeacher Dialogue|Playback")
	FString TargetTeacherActorNameContains = TEXT("BP_teacher");

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "MetaTeacher Dialogue|Playback")
	FString WavPathPropertyName = TEXT("PathToWav");

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "MetaTeacher Dialogue|Playback")
	FString PlaybackFunctionName = TEXT("TriggerSpeechReady");

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "MetaTeacher Dialogue|Playback")
	bool bAutoTriggerTeacherBehaviorPlan = true;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "MetaTeacher Dialogue|Playback")
	bool bUseSafeValueExpressionFromBackend = true;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "MetaTeacher Dialogue|Playback")
	FString TeacherBehaviorPlanPath = TEXT("D:/ue_proj/ccc/Saved/MetaTeacher/teacher_behavior_plan.json");

	UFUNCTION(BlueprintCallable, Category = "MetaTeacher Dialogue")
	void ShowDialogueUI();

	UFUNCTION(BlueprintCallable, Category = "MetaTeacher Dialogue")
	void HideDialogueUI();

	UFUNCTION(BlueprintCallable, Category = "MetaTeacher Dialogue")
	void SubmitUserText(const FString& UserText);

private:
	TSharedPtr<SWidget> RootWidget;
	TSharedPtr<SVerticalBox> MessageList;
	TSharedPtr<SScrollBox> MessageScrollBox;
	TSharedPtr<SEditableTextBox> InputTextBox;
	TSharedPtr<STextBlock> TotalTokensText;
	TSharedPtr<STextBlock> LastTokensText;
	TSharedPtr<STextBlock> StyleStatusText;
	TSharedPtr<FSlateRoundedBoxBrush> PanelBrush;
	TSharedPtr<FSlateRoundedBoxBrush> InputBrush;
	TSharedPtr<FSlateRoundedBoxBrush> StylePanelBrush;
	TSharedPtr<FSlateRoundedBoxBrush> UserBubbleBrush;
	TSharedPtr<FSlateRoundedBoxBrush> TeacherBubbleBrush;
	TSharedPtr<FSlateRoundedBoxBrush> SystemBubbleBrush;
	TSharedPtr<FSlateRoundedBoxBrush> TokenHudBrush;

	bool bWaitingForBackend = false;
	bool bStyleStatusRequestInFlight = false;
	int32 TotalTokens = 0;
	int32 LastTokens = 0;
	int32 LastSeenStyleRevision = INDEX_NONE;
	FString SelectedTeacherStyle = TEXT("calm_explain");
	int32 ShowDialogueRetryCount = 0;
	FTimerHandle ShowDialogueRetryTimerHandle;
	FTimerHandle StyleStatusPollTimerHandle;

	TSharedRef<SWidget> BuildDialogueWidget();
	TSharedRef<SWidget> BuildStyleSelectorWidget();
	void AppendMessage(const FString& Speaker, const FString& Message);
	void RetryShowDialogueUI();
	void SendCurrentInput();
	void SendChatRequest(const FString& UserText);
	void SendChatRequestViaDirectSocket(const FString& Url, const FString& Body);
	void SelectTeacherStyle(const FString& StyleName);
	void SendStyleSelectionRequest(const FString& StyleName);
	void UpdateStyleStatusText();
	FString GetTeacherStyleDisplayName(const FString& StyleName) const;
	FLinearColor GetTeacherStyleButtonColor(const FString& StyleName) const;
	void StartStyleStatusPolling();
	void StopStyleStatusPolling();
	void PollStyleStatus();
	void SendStyleStatusRequestViaDirectSocket(const FString& Url);
	void HandleChatResponse(FHttpRequestPtr Request, FHttpResponsePtr Response, bool bWasSuccessful);
	void HandleChatResponseContent(bool bWasSuccessful, int32 ResponseCode, const FString& Content, const FString& ErrorMessage);
	void HandleStyleStatusResponseContent(bool bWasSuccessful, int32 ResponseCode, const FString& Content);
	void UpdateTokenText();
	void UpdateTokensFromResponse(const TSharedPtr<FJsonObject>& JsonObject);
	void TryTriggerTeacherPlayback(const FString& WavPath, const FString& BehaviorPlanPath, bool bAllowBehaviorPlan);
	bool TryTriggerPlaybackFromBehaviorPlanFile(const FString& Reason);
	bool TryTriggerSafeValueExpression(const FString& JsonPath);
	AActor* FindTeacherActorForPlayback() const;
	bool SetTeacherWavPath(AActor* TeacherActor, const FString& WavPath) const;
	bool CallTeacherPlaybackFunction(AActor* TeacherActor) const;
	bool TriggerTeacherBehaviorPlan(AActor* TeacherActor, const FString& BehaviorPlanPath) const;
};
