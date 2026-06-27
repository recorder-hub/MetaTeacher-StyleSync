// Copyright Epic Games, Inc. All Rights Reserved.

using UnrealBuildTool;

public class ccc : ModuleRules
{
	public ccc(ReadOnlyTargetRules Target) : base(Target)
	{
		PCHUsage = PCHUsageMode.UseExplicitOrSharedPCHs;
	
		PublicDependencyModuleNames.AddRange(new string[] {
			"Core",
			"CoreUObject",
			"Engine",
			"InputCore",
			"EnhancedInput",
			"ACECore",
			"ACERuntime",
			"HTTP",
			"Json",
			"JsonUtilities",
			"AnimGraphRuntime",
			"Sockets",
			"Networking",
			"Slate",
			"SlateCore",
			"UMG",
			"ControlRig"
		});

		PrivateDependencyModuleNames.AddRange(new string[] {  });

		// Uncomment if you are using Slate UI
		// PrivateDependencyModuleNames.AddRange(new string[] { "Slate", "SlateCore" });
		
		// Uncomment if you are using online features
		// PrivateDependencyModuleNames.Add("OnlineSubsystem");

		// To include OnlineSubsystemSteam, add it to the plugins section in your uproject file with the Enabled attribute set to true
	}
}
