#include "LabGameMode.h"
#include "Components/PointLightComponent.h"
#include "Components/StaticMeshComponent.h"
#include "Engine/Engine.h"
#include "Engine/PointLight.h"
#include "Engine/StaticMesh.h"
#include "Engine/StaticMeshActor.h"
#include "Engine/World.h"
#include "GameFramework/PlayerController.h"
#include "GameFramework/SpectatorPawn.h"
#include "HAL/IConsoleManager.h"
#include "Materials/MaterialInstanceDynamic.h"
#include "Misc/CommandLine.h"
#include "Misc/Parse.h"
#include "ProfilingDebugging/CsvProfiler.h"
#include "ShaderCompiler.h"

namespace
{
	constexpr int32 WarmupFrames = 900;
	constexpr int32 CaptureFrames = 1200;
	constexpr int32 NumUnits = 3000;
	constexpr int32 NumLights = 24;
	constexpr int32 NumProps = 7500;
	constexpr int32 NumRecords = 300000;

	using enum ELabLoad;
	const TArray<FLabWindow> WarmupSchedule = {
		{ Ticks, 200, 240, 3000 }, { Shadows, 260, 400, 24 }, { ScreenPercentage, 420, 480, 300 },
		{ ScreenPercentage, 500, 560, 260 }, { DrawCalls, 580, 780, NumProps } };
	const TArray<FLabWindow> Schedules[] = {
		{},
		{ { Ticks, 360, 599, 3000 } },
		{ { ScreenPercentage, 840, 1019, 300 } },
		{ { Ticks, 360, 599, 3000 }, { Shadows, 840, 1019, 24 }, { GarbageCollection, 1110, 1110, 1 } },
		{ { Ticks, 500, 739, 3000 }, { ScreenPercentage, 500, 739, 300 } },
		{ { Ticks, 300, 499, 2300 }, { ScreenPercentage, 800, 999, 260 } },
		{ { Ticks, 150, 249, 3000 }, { ScreenPercentage, 330, 429, 300 }, { GarbageCollection, 520, 520, 1 },
		  { DrawCalls, 620, 719, NumProps }, { Ticks, 800, 899, 2600 }, { ScreenPercentage, 1000, 1099, 270 } },
		{ { GarbageCollection, 200, 200, 1 }, { Ticks, 400, 559, 2800 }, { DrawCalls, 700, 899, NumProps }, { ScreenPercentage, 980, 1079, 280 } },
		{ { DrawCalls, 300, 449, NumProps }, { Ticks, 300, 449, 3000 }, { ScreenPercentage, 700, 849, 275 }, { Ticks, 950, 1049, 2400 }, { GarbageCollection, 1120, 1120, 1 } },
		{ { Ticks, 300, 499, 2700 }, { GarbageCollection, 400, 400, 1 }, { ScreenPercentage, 700, 849, 275 }, { DrawCalls, 950, 1099, NumProps } },
		{ { ScreenPercentage, 250, 449, 285 }, { GarbageCollection, 350, 350, 1 }, { Ticks, 600, 749, 2500 }, { ScreenPercentage, 900, 1049, 265 } } };
}

ALabUnit::ALabUnit()
{
	PrimaryActorTick.bCanEverTick = true;
	PrimaryActorTick.bStartWithTickEnabled = false;
}

void ALabUnit::Tick(float DeltaSeconds)
{
	Super::Tick(DeltaSeconds);
	for (int32 i = 1; i <= 400; ++i)
	{
		Accum += FMath::Sin(Accum + i * DeltaSeconds);
	}
}

ALabGameMode::ALabGameMode()
{
	PrimaryActorTick.bCanEverTick = true;
	DefaultPawnClass = ASpectatorPawn::StaticClass();
}

void ALabGameMode::BeginPlay()
{
	Super::BeginPlay();
	FParse::Value(FCommandLine::Get(), TEXT("LabCase="), LabCase);

	UWorld* World = GetWorld();
	UStaticMesh* Cube = LoadObject<UStaticMesh>(nullptr, TEXT("/Engine/BasicShapes/Cube.Cube"));
	auto SpawnCube = [&](const FVector& Location, const FVector& Scale)
	{
		AStaticMeshActor* Actor = World->SpawnActor<AStaticMeshActor>(Location, FRotator::ZeroRotator);
		Actor->SetMobility(EComponentMobility::Movable);
		Actor->GetStaticMeshComponent()->SetStaticMesh(Cube);
		Actor->SetActorScale3D(Scale);
	};
	SpawnCube(FVector(0, 0, -60), FVector(100, 100, 1));
	for (int32 X = 0; X < 30; ++X)
	{
		for (int32 Y = 0; Y < 30; ++Y)
		{
			SpawnCube(FVector((X - 15) * 250, (Y - 15) * 250, 50), FVector(1, 1, 1 + (X * 7 + Y * 3) % 4));
		}
	}
	for (int32 i = 0; i < NumLights; ++i)
	{
		APointLight* Light = World->SpawnActor<APointLight>(FVector((i % 6 - 2.5) * 1100, (i / 6 - 1.5) * 1400, 700), FRotator::ZeroRotator);
		UPointLightComponent* Component = Light->PointLightComponent;
		Component->SetMobility(EComponentMobility::Movable);
		Component->SetAttenuationRadius(2500.f);
		Component->SetIntensity(20000.f);
		Component->SetCastShadows(false);
		Lights.Add(Component);
	}
	for (int32 i = 0; i < NumUnits; ++i)
	{
		Units.Add(World->SpawnActor<ALabUnit>());
	}
	UMaterialInterface* Base = Cube->GetMaterial(0);
	for (int32 i = 0; i < NumProps; ++i)
	{
		AStaticMeshActor* Prop = World->SpawnActor<AStaticMeshActor>(FVector((i % 100 - 50) * 70, (i / 100 - 37) * 90, 500), FRotator::ZeroRotator);
		UStaticMeshComponent* Mesh = Prop->GetStaticMeshComponent();
		Prop->SetMobility(EComponentMobility::Movable);
		Mesh->SetStaticMesh(Cube);
		Mesh->SetMaterial(0, UMaterialInstanceDynamic::Create(Base, Prop));
		Prop->SetActorScale3D(FVector(0.2f));
		Prop->SetActorHiddenInGame(true);
		Props.Add(Prop);
	}
	Records.Reserve(NumRecords);
	for (int32 i = 0; i < NumRecords; ++i)
	{
		Records.Add(NewObject<ULabRecord>(this));
	}
}

void ALabGameMode::ApplyLoads(TConstArrayView<FLabWindow> Windows, int32 Frame)
{
	TMap<ELabLoad, int32> Wanted;
	for (const FLabWindow& Window : Windows)
	{
		if (Frame >= Window.First && Frame <= Window.Last) { Wanted.Add(Window.Load, Window.Amount); }
	}
	for (ELabLoad Load : { Ticks, Shadows, ScreenPercentage, DrawCalls, GarbageCollection })
	{
		const int32 Amount = Wanted.FindRef(Load);
		if (Current.FindRef(Load) != Amount)
		{
			Current.Add(Load, Amount);
			SetLoad(Load, Amount);
		}
	}
}

void ALabGameMode::SetLoad(ELabLoad Load, int32 Amount)
{
	switch (Load)
	{
	case Ticks:
		for (int32 i = 0; i < Units.Num(); ++i) { Units[i]->SetActorTickEnabled(i < Amount); }
		break;
	case Shadows:
		for (int32 i = 0; i < Lights.Num(); ++i) { Lights[i]->SetCastShadows(i < Amount); }
		break;
	case ScreenPercentage:
		IConsoleManager::Get().FindConsoleVariable(TEXT("r.ScreenPercentage"))->Set(Amount > 0 ? float(Amount) : 100.f, ECVF_SetByCode);
		break;
	case DrawCalls:
		for (int32 i = 0; i < Props.Num(); ++i) { Props[i]->SetActorHiddenInGame(i >= Amount); }
		break;
	case GarbageCollection:
		if (Amount > 0)
		{
			Records.Empty();
			GEngine->ForceGarbageCollection(true);
		}
		break;
	}
}

void ALabGameMode::Tick(float DeltaSeconds)
{
	Super::Tick(DeltaSeconds);

	if (APlayerController* PC = GetWorld()->GetFirstPlayerController())
	{
		if (APawn* Pawn = PC->GetPawn()) { Pawn->SetActorLocation(FVector(-4500, 0, 2600)); }
		PC->SetControlRotation(FRotator(-30, 0, 0));
	}

	if (CaptureFrame < 0)
	{
		// Run every load once in all cases so shaders and pipeline states are ready before capture.
		++WarmupFrame;
		ApplyLoads(WarmupSchedule, WarmupFrame);
		const bool bCompiling = GShaderCompilingManager && GShaderCompilingManager->IsCompiling();
		if (WarmupFrame >= WarmupFrames && !bCompiling)
		{
			CaptureFrame = 0;
			FCsvProfiler::Get()->BeginCapture(CaptureFrames);
		}
		return;
	}

	++CaptureFrame;
	ApplyLoads(Schedules[FMath::Clamp(LabCase, 0, int32(UE_ARRAY_COUNT(Schedules)) - 1)], CaptureFrame);
}
