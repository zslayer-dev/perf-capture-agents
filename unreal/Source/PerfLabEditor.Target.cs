using UnrealBuildTool;
public class PerfLabEditorTarget : TargetRules
{
	public PerfLabEditorTarget(TargetInfo Target) : base(Target)
	{
		Type = TargetType.Editor;
		DefaultBuildSettings = BuildSettingsVersion.Latest;
		IncludeOrderVersion = EngineIncludeOrderVersion.Latest;
		ExtraModuleNames.Add("PerfLab");
	}
}
