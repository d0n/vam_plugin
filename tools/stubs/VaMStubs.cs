// Compile-only stubs of the VaM 1.22 API surface used by the plugin (NOT shipped).
//
// Only members with public evidence of use in sandboxed VaM plugins are declared here, so the
// compile check fails if the plugin starts using anything else. Each group names its evidence
// (keys E1..E33 = links in docs/API_AUDIT.md). Deliberately NOT declared:
// JSONStorable.GetActionNames, FileManagerSecure.GetFiles(dir, pattern),
// UnityEngine.Networking / UnityWebRequest (no stub file exists for them at all).
#pragma warning disable 0067, 0649, 0169, 1591
using System;
using System.Collections;
using System.Collections.Generic;
using UnityEngine;
using UnityEngine.UI;

public partial class SuperController : MonoBehaviour
{
    public bool freezeAnimation;                     // E46 (vam-timeline, vam-devtools: read)
    public void SetFreezeAnimation(bool freeze) { } // E46 (TittyMagic CalibrationHelper.cs, KeyboardShortcuts)
    public static SuperController singleton;
    public static void LogMessage(string m) { }                       // E9
    public static void LogError(string m) { }                         // E9, E12
    public string NormalizeMediaPath(string path) { return path; }    // E1, E3 (before QueueClip)
    public string NormalizeLoadPath(string path) { return path; }     // E1 (Dollmaster.cs L295), E3 (FreeMMD L318, mmd2timeline L194): GetClip(existing) key
    public string NormalizePath(string path) { return path; }         // E7 (preset browse path)
    public CameraTarget centerCameraTarget;                           // E12 L647 (the player's view; .transform)
    public List<Atom> GetAtoms() { return null; }                     // E12 L180, L759, L797
    // E37 (vam-timeline ImportExportScreen.cs L200/L202): VaM's file browser; picks a file and calls back with its path.
    // Version 76: the long form with the shortcut list (E37 L200: ..., false, true, false, null, false, shortcuts).
    public void GetMediaPathDialog(FileBrowserCallback callback, string filter = "", string suggestedFolder = null,
        bool fullComputerBrowse = true, bool showDirs = true, bool showKeepOpt = false, string fileRemovePrefix = null,
        bool hideExtenstion = false, List<MVR.FileManagementSecure.ShortCut> shortCuts = null) { }
}

public delegate void FileBrowserCallback(string path);                // E37 (callback of GetMediaPathDialog)

public partial class CameraTarget : MonoBehaviour                              // E12 L647
{
    public static CameraTarget centerTarget;                          // E30 (AutoPupil L191, L205)
    public Camera targetCamera;                                       // E30 (AutoPupil L191, L205)
}

public partial class SkyshopLightController : JSONStorable                     // E31 (SkyshopLightController.singleton; "showSkybox" via GetBoolJSONParam)
{
    public static SkyshopLightController singleton;
}

public partial struct HSVColor { public float H; public float S; public float V; }   // E32 (AmbientLightRig L125, L181)
public partial class HSVColorPicker : MonoBehaviour
{
    public static HSVColor RGBToHSV(float r, float g, float b) { return new HSVColor(); }   // E32 (TemplateWithSamples L36)
}
public partial class JSONStorableColor : JSONStorableParam                     // E32 (TemplateWithSamples L37; AmbientLightRig L127)
{
    public HSVColor val;
    public JSONStorableColor(string name, HSVColor startingColor, JSONStorableColor.SetJSONColorCallback cb) { }
    public delegate void SetJSONColorCallback(JSONStorableColor jcolor);
}
public partial class UIDynamicColorPicker : UIDynamic { }                     // E18 (VamHeightPlugin UI.cs L867, L1506)

public partial class Atom : MonoBehaviour
{
    public FreeControllerV3[] freeControllers;                        // E12 L164, L178; E28 L83
    public FreeControllerV3 mainController;                           // E12 L812, L957
    public string uid;
    public string type;                                               // E12 ("Person" check)
    public JSONStorable GetStorableByID(string id) { return null; }   // E1, E4, E6, E12
    public List<string> GetStorableIDs() { return null; }             // E8 (find Timeline storable)
}

public partial class JSONStorable : MonoBehaviour
{
    public string storeId;                                            // E1
    public Atom containingAtom;
    public void RegisterBool(JSONStorableBool p) { }                  // E9, E16
    public void RegisterFloat(JSONStorableFloat p) { }                // E4
    public void RegisterString(JSONStorableString p) { }              // E9
    public void RegisterStringChooser(JSONStorableStringChooser p) { }// E9, E16
    public void RegisterAction(JSONStorableAction a) { }              // E9, E12
    public void RegisterColor(JSONStorableColor p) { }                // E32 (TemplateWithSamples L38, AmbientLightRig L131)
    public void SetColorParamValue(string n, HSVColor c) { }           // E32 (AmbientLightRig L214)
    public JSONStorableFloat GetFloatJSONParam(string n) { return null; }                 // E12
    public void SetFloatParamValue(string n, float v) { }                                  // E38 (EasyMoan L1218-1219: head audio minDistance / maxDistance)
    public JSONStorableBool GetBoolJSONParam(string n) { return null; }                   // E12
    public JSONStorableString GetStringJSONParam(string n) { return null; }               // E13
    public JSONStorableStringChooser GetStringChooserJSONParam(string n) { return null; } // E13
    public JSONStorableUrl GetUrlJSONParam(string n) { return null; }                     // E7
    public void CallAction(string n) { }                                                  // E7, E8
    public void CallAction(string n, NamedAudioClip clip) { }                             // E29 (MacGruber Breathe.cs L209: "PlayNow" with a clip)
    public SimpleJSON.JSONClass GetJSON(bool includePhysical = true, bool includeAppearance = true, bool forceStore = false) { return null; } // E1 (L288, PluginManager)
}

public partial class MVRPluginManager : JSONStorable { }                       // E1 (L287, GetStorableByID("PluginManager"))

public partial class JSONStorableParam { public string name; public bool isStorable = true; public bool isRestorable = true; }   // E12 L66 (isStorable / isRestorable)
public partial class JSONStorableBool : JSONStorableParam
{
    public delegate void SetBoolCallback(bool v);
    public JSONStorableBool(string name, bool startingValue, SetBoolCallback callback) { }
    public bool val;
}
public partial class JSONStorableFloat : JSONStorableParam
{
    public delegate void SetFloatCallback(float v);
    public JSONStorableFloat(string name, float startingValue, SetFloatCallback callback, float minValue, float maxValue, bool constrain = true, bool interactable = true) { }
    public float val;
}
public partial class JSONStorableString : JSONStorableParam
{
    public delegate void SetStringCallback(string v);
    public JSONStorableString(string name, string startingValue) { }
    public JSONStorableString(string name, string startingValue, SetStringCallback callback) { }
    public string val;
    public InputField inputField;                                     // E14
}
public partial class JSONStorableStringChooser : JSONStorableParam
{
    public delegate void SetStringCallback(string v);
    public JSONStorableStringChooser(string name, List<string> choices, string startingValue, string displayName, SetStringCallback callback) { }
    public string val;
    public List<string> choices { get; set; }                         // E9 (choices = ...), E25 (on a shown popup)
    public List<string> displayChoices { get; set; }                  // E24 (set together with choices)
    public delegate void PopupOpenCallback();
    public PopupOpenCallback popupOpenCallback;                       // E25 (Embody, Timeline)
}
public partial class JSONStorableUrl : JSONStorableParam { public string val; } // E7
public partial class JSONStorableAction
{
    public delegate void ActionCallback();
    public JSONStorableAction(string name, ActionCallback callback) { } // E9, E12
}

public partial class UIDynamic : MonoBehaviour { public float height; }
public partial class UIDynamicToggle : UIDynamic { }
public partial class UIDynamicSlider : UIDynamic { public string label; }   // label: E26 (TittyMagic, ExpressionRND)
public partial class UIDynamicPopup : UIDynamic { }
public partial class UIDynamicButton : UIDynamic { public Button button; public Text buttonText; }   // buttonText: E27
public partial class UIDynamicTextField : UIDynamic { public Text UItext; }   // E14

public partial class MVRScript : JSONStorable
{
    public virtual void Init() { }
    public UIDynamicToggle CreateToggle(JSONStorableBool p, bool rightSide = false) { return null; }        // E12
    public UIDynamicSlider CreateSlider(JSONStorableFloat p, bool rightSide = false) { return null; }       // E12
    public UIDynamicPopup CreatePopup(JSONStorableStringChooser p, bool rightSide = false) { return null; }  // E16
    public UIDynamicPopup CreateScrollablePopup(JSONStorableStringChooser p, bool rightSide = false) { return null; }  // E24
    public UIDynamicTextField CreateTextField(JSONStorableString p, bool rightSide = false) { return null; } // E12
    public UIDynamicButton CreateButton(string label, bool rightSide = false) { return null; }        // E1, E3
    public UIDynamicColorPicker CreateColorPicker(JSONStorableColor p, bool rightSide = false) { return null; }   // E32, E18 L867
    public Transform UITransform;                                     // E12 L1271, E11 L206 (UITransform.gameObject.activeInHierarchy: the plugin UI is open)
    // Tabs: remove the controls of the old tab, create the new ones.                     E17, E18
    public void RemoveToggle(UIDynamicToggle t) { }
    public void RemoveSlider(UIDynamicSlider s) { }
    public void RemovePopup(UIDynamicPopup p) { }
    public void RemoveButton(UIDynamicButton b) { }
    public void RemoveTextField(UIDynamicTextField t) { }
    public void RemoveColorPicker(UIDynamicColorPicker c) { }        // E18 L1506
}

public partial class DAZMorph { public float morphValue; }                    // E4
public partial class GenerateDAZMorphsControlUI
{
    public DAZMorph GetMorphByDisplayName(string n) { return null; }  // E4
    public DAZMorph GetMorphByUid(string n) { return null; }          // E5
}
public partial class DAZCharacterSelector : JSONStorable { public GenerateDAZMorphsControlUI morphsControlUI; } // E4

public partial class NamedAudioClip { public string uid; public AudioClip sourceClip; public AudioClip clipToPlay; }   // uid: E1; sourceClip (null until loaded): E33 (CustomTrigger.cs L82); clipToPlay: E33 L86
public partial class URLAudioClip : NamedAudioClip { }
public partial class URLAudioClipManager : MonoBehaviour
{
    public static URLAudioClipManager singleton;
    public URLAudioClip QueueClip(string url, string category = null) { return null; } // E1, E3
    public NamedAudioClip GetClip(string uid) { return null; }                         // E1, E3
    public bool RemoveClip(NamedAudioClip clip) { return true; }                       // E2
}
public partial class AudioSourceControl : JSONStorable
{
    public AudioSource audioSource;                                   // E3
    public float volume;                                              // E2
    public void PlayNow(NamedAudioClip clip) { }                      // E1, E2
    public void PlayNowClearQueue(NamedAudioClip clip) { }            // E3 (FreeMMD.cs L176)
    public NamedAudioClip playingClip;                                // E36 (Dollmaster BreathController.cs L78)
    public void Stop() { }                                            // E3
}

public partial class FreeControllerV3 : JSONStorable                          // E6 (headControl transform)
{
    public enum RotationState { On, Off, Following, Hold, Lock, ParentLink, PhysicsLink }
    public RotationState currentRotationState;                        // E2
    public Transform control;                                         // E12 L678, L704; E28 L109, L209 (control.position)
}

public partial class EyesControl : JSONStorable                               // E12 L159; E28 L79 (GetStorableByID("Eyes"))
{
    public enum LookMode { Target, Custom }                           // E12 L681, L686 (the real enum has more values; only evidenced ones are declared)
    public LookMode currentLookMode;                                  // E12 L652, L681, L732; E28 L108, L116, L167
}

namespace MVR.FileManagementSecure                                    // E15 (official), E10, E11
{
    public static partial class FileManagerSecure
    {
        public static bool FileExists(string path, bool onlySystemFiles = false) { return false; } // E10
        public static string ReadAllText(string path) { return null; }                             // E11
        public static void WriteAllText(string path, string text) { }                              // E11, E20
        public static void DeleteFile(string path) { }                                             // E10
        public static void CreateDirectory(string path) { }                                        // E10, E11
        public static string[] GetFiles(string dir) { return null; }                               // E11
        public static string NormalizePath(string path) { return path; }                           // E37 (vam-timeline ImportExportScreen.cs L214)
        // E37 (vam-timeline ImportExportScreen.cs L199, official API doc E15): the file browser shortcuts of a folder
        // (the folder itself plus every add-on package that has it), version 76 Add Pose.
        public static List<ShortCut> GetShortCutsForDirectory(string dir, bool allowNavigationAboveRegularDirectories = false,
            bool useFullPaths = false, bool generateAllFlattenedShortcut = false, bool includeRegularDirsInFlattenedShortcut = false) { return null; }
    }
    public partial class ShortCut { }                                                              // E37 (only passed through)
}

namespace SimpleJSON
{
    // Mirrors the old (Bunny83) SimpleJSON bundled with VaM.
    public partial class JSONNode
    {
        public virtual JSONNode this[string key] { get { return null; } set { } }
        public virtual JSONNode this[int index] { get { return null; } set { } }
        public virtual string Value { get { return ""; } set { } }
        public virtual int Count { get { return 0; } }
        public virtual void Add(JSONNode item) { }
        public virtual JSONNode Remove(int index) { return null; }
        public virtual int AsInt { get; set; }
        public virtual float AsFloat { get; set; }
        public virtual double AsDouble { get; set; }
        public virtual bool AsBool { get; set; }
        public static implicit operator JSONNode(string s) { return new JSONData(s); }
    }
    public partial class JSONData : JSONNode { public JSONData(string s) { } }
    public partial class JSONArray : JSONNode, IEnumerable { public IEnumerator GetEnumerator() { yield break; } }
    public partial class JSONClass : JSONNode, IEnumerable { public IEnumerator GetEnumerator() { yield break; } }
    public static partial class JSON { public static JSONNode Parse(string s) { return null; } }
}
