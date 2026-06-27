#pragma once

#include "CoreMinimal.h"
#include "Kismet/BlueprintFunctionLibrary.h"
#include "MetaTeacherACEExporter.generated.h"

UCLASS()
class CCC_API UMetaTeacherACEExporter : public UBlueprintFunctionLibrary
{
	GENERATED_BODY()

public:
	UFUNCTION(BlueprintCallable, Category = "MetaTeacher|ACE")
	static bool ExportA2FToLiveLinkCsv(
		const FString& WavPath,
		const FString& CsvPath,
		FName A2FProviderName = FName(TEXT("Default")),
		float TimeoutSeconds = 600.0f);
};
