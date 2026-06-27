#pragma once

#include "CoreMinimal.h"
#include "Blueprint/UserWidget.h"
#include "GameFramework/Actor.h"
#include "MetaTeacherSimpleDialogueUIActor.generated.h"

class UBorder;
class UButton;
class UEditableTextBox;
class UScrollBox;
class UTextBlock;
class UVerticalBox;

UCLASS()
class CCC_API UMetaTeacherSimpleDialogueWidget : public UUserWidget
{
	GENERATED_BODY()

public:
	void InitializeForOwner(class AMetaTeacherSimpleDialogueUIActor* InOwner);
	void AddChatLine(const FString& Speaker, const FString& Message);
	void SetActiveStyleLabel(const FString& Label);
	void SetBusy(bool bBusy);

protected:
	virtual void NativeConstruct() override;

private:
	UPROPERTY()
	TObjectPtr<UVerticalBox> MessageList = nullptr;

	UPROPERTY()
	TObjectPtr<UScrollBox> MessageScrollBox = nullptr;

	UPROPERTY()
	TObjectPtr<UEditableTextBox> InputTextBox = nullptr;

	UPROPERTY()
	TObjectPtr<UTextBlock> StyleLabelText = nullptr;

	UPROPERTY()
	TObjectPtr<UTextBlock> StatusText = nullptr;

	TWeakObjectPtr<class AMetaTeacherSimpleDialogueUIActor> OwnerActor;

	bool bTreeBuilt = false;

	void BuildWidgetTree();
	UButton* AddStyleButton(UVerticalBox* Parent, const FString& Label, const FLinearColor& Color);
	void SubmitCurrentInput();

	UFUNCTION()
	void HandleSendClicked();

	UFUNCTION()
	void HandleInputCommitted(const FText& Text, ETextCommit::Type CommitMethod);

	UFUNCTION()
	void HandleCalmClicked();

	UFUNCTION()
	void HandleSmileClicked();

	UFUNCTION()
	void HandleQuestionClicked();

	UFUNCTION()
	void HandleSeriousClicked();

	UFUNCTION()
	void HandleThinkingClicked();
};

UCLASS()
class CCC_API AMetaTeacherSimpleDialogueUIActor : public AActor
{
	GENERATED_BODY()

public:
	AMetaTeacherSimpleDialogueUIActor();

	virtual void BeginPlay() override;
	virtual void EndPlay(const EEndPlayReason::Type EndPlayReason) override;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "MetaTeacher Simple UI")
	bool bShowOnBeginPlay = true;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "MetaTeacher Simple UI")
	FString BackendUrl = TEXT("http://127.0.0.1:8000/chat");

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "MetaTeacher Simple UI")
	FString StyleSelectUrl = TEXT("http://127.0.0.1:8000/style/select");

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "MetaTeacher Simple UI")
	FString SessionId = TEXT("default");

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "MetaTeacher Simple UI")
	FString SelectedTeacherStyle = TEXT("calm_explain");

	bool bHasExplicitStyleSelection = false;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "MetaTeacher Simple UI|Playback")
	bool bPlayReturnedWav = true;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "MetaTeacher Simple UI|Playback")
	bool bPlayReturnedSafeValue = true;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "MetaTeacher Simple UI|Playback")
	bool bSpawnSafeValuePlayerIfMissing = true;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "MetaTeacher Simple UI|Playback")
	FString TargetTeacherActorNameContains = TEXT("BP_teacher");

	UFUNCTION(BlueprintCallable, Category = "MetaTeacher Simple UI")
	void ShowSimpleUI();

	UFUNCTION(BlueprintCallable, Category = "MetaTeacher Simple UI")
	void HideSimpleUI();

	UFUNCTION(BlueprintCallable, Category = "MetaTeacher Simple UI")
	void SubmitUserText(const FString& UserText);

	UFUNCTION(BlueprintCallable, Category = "MetaTeacher Simple UI")
	void SelectTeacherStyle(const FString& StyleName);

	FString GetTeacherStyleDisplayName(const FString& StyleName) const;

private:
	UPROPERTY()
	TObjectPtr<UMetaTeacherSimpleDialogueWidget> RuntimeWidget = nullptr;

	bool bWaitingForBackend = false;
	int32 TotalTokens = 0;
	int32 LastTokens = 0;

	void SendStyleSelectionRequest();
	void HandleChatResponseContent(bool bWasSuccessful, int32 ResponseCode, const FString& Content, const FString& ErrorMessage);
	void UpdateTokenStatus();
	bool TryTriggerSafeValueExpression(const FString& JsonPath);
	bool TryPlayWav(const FString& WavPath);
	void AppendSystemLine(const FString& Message);
};
