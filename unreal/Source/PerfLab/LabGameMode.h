#pragma once
#include "CoreMinimal.h"
#include "GameFramework/Actor.h"
#include "GameFramework/GameModeBase.h"
#include "LabGameMode.generated.h"

UCLASS()
class ALabUnit : public AActor
{
	GENERATED_BODY()
public:
	ALabUnit();
	virtual void Tick(float DeltaSeconds) override;
	float Accum = 0.f;
};

UCLASS()
class ULabRecord : public UObject
{
	GENERATED_BODY()
};

enum class ELabLoad : uint8 { Ticks, Shadows, ScreenPercentage, DrawCalls, GarbageCollection };

struct FLabWindow
{
	ELabLoad Load;
	int32 First;
	int32 Last;
	int32 Amount;
};

// Builds the same scene for every case; -LabCase=N only selects the schedule of loads.
UCLASS()
class ALabGameMode : public AGameModeBase
{
	GENERATED_BODY()
public:
	ALabGameMode();
	virtual void BeginPlay() override;
	virtual void Tick(float DeltaSeconds) override;

private:
	void ApplyLoads(TConstArrayView<FLabWindow> Windows, int32 Frame);
	void SetLoad(ELabLoad Load, int32 Amount);

	UPROPERTY() TArray<TObjectPtr<ALabUnit>> Units;
	UPROPERTY() TArray<TObjectPtr<class UPointLightComponent>> Lights;
	UPROPERTY() TArray<TObjectPtr<AActor>> Props;
	UPROPERTY() TArray<TObjectPtr<ULabRecord>> Records;
	TMap<ELabLoad, int32> Current;
	int32 LabCase = 0;
	int32 WarmupFrame = 0;
	int32 CaptureFrame = -1;
};
