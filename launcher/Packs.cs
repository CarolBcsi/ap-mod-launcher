// AP Mod Launcher: packs (src/ap_modding/packs.py).
// A pack is a set of edits of its own (My edits is the first one); the arrows next to its name
// switch packs. Groups give many characters of a pack the settings of one template edit, and
// Change for all sets a few chosen settings in many edits at once (everything else stays).
using System;
using System.Collections.Generic;
using System.Globalization;
using System.Linq;
using System.Threading.Tasks;
using System.Web.Script.Serialization;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Media;

namespace ApModding.Launcher {
    public sealed partial class LauncherWindow {
        const string DefaultPack = "My edits";
        List<string> packNames = new List<string> { DefaultPack };
        Dictionary<string, object> packInfo;        // state's "pack": name, default, edits, groups
        Dictionary<string, object> characterData;   // launcher_api characters
        bool packSwitched;                          // the edit rows are built anew for the new pack
        bool dialogPreview;                         // --preview: build a window, do not show it
        Window previewDialog;

        string PackName() { return packInfo != null ? Backend.Text(packInfo, "name") : DefaultPack; }

        void WirePacks() {
            Element<Button>("PackPrev").Click += async (s, e) => await StepPack(-1);
            Element<Button>("PackNext").Click += async (s, e) => await StepPack(1);
            Element<FrameworkElement>("PackSwitcher").MouseWheel += async (s, e) => { e.Handled = true; await StepPack(e.Delta > 0 ? -1 : 1); };
            Element<Button>("PackNew").Click += async (s, e) => await NewPack();
            Element<Button>("PackDelete").Click += async (s, e) => await DeletePack();
            Element<Button>("PackGroups").Click += async (s, e) => await ShowGroups();
            Element<Button>("ChangeAll").Click += async (s, e) => await ShowChangeAll();
        }

        // false: the state is about another pack than the chosen one (an answer that crossed a
        // pack switch); its edits are not shown, and the chosen pack stays chosen.
        bool FillPacks(Dictionary<string, object> state) {
            var names = Backend.List(state, "packs").Select(p => (string)p).ToList();
            if (names.Count > 0) packNames = names;
            string chosen = String.IsNullOrEmpty(settings.Pack) ? DefaultPack : settings.Pack;
            if (!packNames.Contains(chosen)) { settings.Pack = ""; Backend.Pack = ""; chosen = DefaultPack; Save(); }   // deleted meanwhile
            var info = state.ContainsKey("pack") ? state["pack"] as Dictionary<string, object> : null;
            if ((info != null ? Backend.Text(info, "name") : DefaultPack) != chosen) return false;
            packInfo = info;
            string name = PackName();
            bool isDefault = name == DefaultPack;
            Text("PackName", name);
            int index = Math.Max(0, packNames.IndexOf(name));
            Element<TextBlock>("PackName").ToolTip = name + "  (pack " + (index + 1) + " of " + packNames.Count + ")";
            foreach (string arrow in new[] { "PackPrev", "PackNext" }) Element<UIElement>(arrow).Visibility = packNames.Count > 1 ? Visibility.Visible : Visibility.Collapsed;
            Element<UIElement>("PackDelete").Visibility = isDefault ? Visibility.Collapsed : Visibility.Visible;
            int groups = packInfo != null ? Backend.List(packInfo, "groups").Count() : 0;
            Element<Button>("PackGroups").Content = groups > 0 ? "Groups (" + groups + ")" : "Groups";
            return true;
        }

        async Task StepPack(int step) {
            if (busy || packNames.Count < 2) return;
            int i = Math.Max(0, packNames.IndexOf(PackName()));
            await ShowPack(packNames[(i + step + packNames.Count) % packNames.Count], null);
        }

        // Show another pack; its ticked edits come back as they were (kept per pack).
        async Task ShowPack(string name, IEnumerable<string> tick) {
            settings.PackEdits[PackName()] = ticked.ToArray();
            settings.Pack = name == DefaultPack ? "" : name;
            Backend.Pack = settings.Pack;
            string[] chosen;
            if (tick != null) chosen = tick.ToArray();
            else if (!settings.PackEdits.TryGetValue(name, out chosen)) chosen = new string[0];
            settings.Edits = chosen;
            ticked = new HashSet<string>(chosen);
            Save();
            packSwitched = true;
            busy = true; Busy(true);
            try { Fill(await Backend.Run(new List<string> { "state" }, null), false); }
            catch (Exception error) { Message("ACTION NEEDED", error.Message); Dot("#F0A79F"); }
            finally { busy = false; Busy(false); UpdateState(); }
        }

        async Task NewPack() {
            if (busy) return;
            string from = PackName();
            var ticks = edits.Where(e => ticked.Contains(e.Name)).Select(e => e.Name).ToList();
            var name = new TextBox { FontSize = 13, Padding = new Thickness(6, 6, 6, 6) };
            var copy = new CheckBox { Content = Plain("Start with copies of the " + ticks.Count + " ticked edits of " + from), IsChecked = ticks.Count > 0, IsEnabled = ticks.Count > 0, Foreground = Brush("#F0EEE6"), Margin = new Thickness(0, 12, 0, 0) };
            var body = new StackPanel();
            body.Children.Add(Caption("Name of the new pack"));
            body.Children.Add(name);
            body.Children.Add(copy);
            body.Children.Add(Note("A pack has its own copy of every edit: what you change in it leaves " + from + " as it is. Switch packs with the arrows next to the pack's name; Start plays the pack shown."));
            var dialog = Dialog("New pack", body, 460, "Make the pack");
            dialog.Loaded += (s, e) => name.Focus();
            if (dialogPreview) { previewDialog = dialog; return; }
            if (dialog.ShowDialog() != true || name.Text.Trim() == "") return;
            var args = new List<string> { "pack-new", "--name", name.Text.Trim() };
            bool copying = copy.IsChecked == true;
            if (copying) { args.Add("--copy-from"); args.Add(from); args.Add("--mods"); args.AddRange(ticks); }
            if (await Run("MAKING THE PACK", args, "PACK MADE")) {
                var made = lastResult != null && lastResult.ContainsKey("pack") ? Backend.Text(lastResult["pack"] as Dictionary<string, object>, "name") : name.Text.Trim();
                await ShowPack(made, copying ? ticks : new List<string>());
            }
        }

        async Task DeletePack() {
            string name = PackName();
            if (busy || name == DefaultPack) return;
            if (MessageBox.Show(Window, "Delete the pack " + name + " and its " + edits.Count + " edits? This cannot be undone.\n\n" + DefaultPack + " and the other packs stay as they are.", "AP Mod Launcher", MessageBoxButton.YesNo, MessageBoxImage.Warning) != MessageBoxResult.Yes) return;
            await ShowPack(DefaultPack, null);   // first away from it, so its ticks are not mixed in
            settings.PackEdits.Remove(name); Save();
            await Run("DELETING THE PACK", new List<string> { "pack-delete", "--name", name }, "PACK DELETED");
        }

        // ------------------------------------------------------------------ groups
        async Task ShowGroups() {
            if (busy) return;
            string pack = PackName();
            if (edits.Count == 0) { MessageBox.Show(Window, "This pack has no edits yet. Make one with Edit first: a group gives its settings to other characters.", "AP Mod Launcher", MessageBoxButton.OK, MessageBoxImage.Information); return; }
            var groups = Backend.List(packInfo, "groups").OfType<Dictionary<string, object>>().ToList();

            var list = new ListBox { Height = 330, Background = Brush("#14243A"), Foreground = Brush("#F0EEE6"), BorderBrush = Brush("#4D8DA2AF") };
            var newGroup = new Button { Content = "New group", Padding = new Thickness(10, 5, 10, 5), Margin = new Thickness(0, 8, 0, 0) };
            var left = new StackPanel { Width = 180 };
            left.Children.Add(list); left.Children.Add(newGroup);

            var nameBox = new TextBox { FontSize = 13, Padding = new Thickness(6, 6, 6, 6) };
            var template = new ComboBox { FontSize = 13, Height = 38, HorizontalContentAlignment = HorizontalAlignment.Left };
            foreach (var e in edits) template.Items.Add(new ComboBoxItem { Content = e.Name + (e.Character != "" ? "  ·  " + e.Character : ""), Tag = e.Name });
            var members = new StackPanel();
            var editChecks = new Dictionary<string, CheckBox>();
            foreach (var e in edits) {
                var box = new CheckBox { Content = Plain(e.Name + (e.Character != "" ? "  ·  " + e.Character : "")), Tag = e.Name, Foreground = Brush("#F0EEE6"), Margin = new Thickness(0, 3, 0, 3) };
                editChecks[e.Name] = box; members.Children.Add(box);
            }
            var newChecks = new List<CheckBox>();   // characters without an edit in this pack
            var outfits = new HashSet<string>(edits.SelectMany(e => e.Outfit));
            var fresh = Backend.List(characterData, "characters").OfType<Dictionary<string, object>>()
                .Where(c => !outfits.Any(o => o.Contains(Backend.Text(c, "skin")))).ToList();
            if (fresh.Count > 0) members.Children.Add(Note("Characters without an edit in this pack (each becomes a new edit of it):"));
            foreach (var c in fresh) {
                string skin = Backend.Text(c, "skin"), cname = Backend.Text(c, "name");
                bool prepared = Backend.Text(c, "prepared") == "True";
                var box = new CheckBox { Content = Plain((cname == Backend.Text(c, "id") ? "Character " + cname : cname) + "  ·  outfit " + skin.Substring(skin.LastIndexOf('_') + 1)), Tag = Backend.Text(c, "id") + "/" + skin, Foreground = Brush(prepared ? "#F0EEE6" : "#93A6B3"), Margin = new Thickness(0, 3, 0, 3), IsEnabled = prepared, ToolTip = prepared ? null : "Open it once with Edit first (it is prepared from the game files then)" };
                newChecks.Add(box); members.Children.Add(box);
            }
            var scroll = new ScrollViewer { Height = 190, Content = members, VerticalScrollBarVisibility = ScrollBarVisibility.Auto };
            var status = new TextBlock { FontSize = 12, Foreground = Brush("#A9D6C2"), TextWrapping = TextWrapping.Wrap, Margin = new Thickness(0, 10, 0, 0), MinHeight = 32 };
            var save = new Button { Content = "Save and update members", Padding = new Thickness(12, 6, 12, 6), BorderBrush = Brush("#E2CE9F") };
            var update = new Button { Content = "Update members", Padding = new Thickness(12, 6, 12, 6), Margin = new Thickness(8, 0, 0, 0), ToolTip = "Send what you changed in the template since the last update (new members get all of it)" };
            var remove = new Button { Content = "Delete group", Padding = new Thickness(12, 6, 12, 6), Margin = new Thickness(8, 0, 0, 0), ToolTip = "The group goes; its edits stay as they are" };
            var actions = new StackPanel { Orientation = Orientation.Horizontal, Margin = new Thickness(0, 12, 0, 0) };
            actions.Children.Add(save); actions.Children.Add(update); actions.Children.Add(remove);

            var right = new StackPanel { Margin = new Thickness(18, 0, 0, 0) };
            right.Children.Add(Caption("Group name (e.g. a body type)"));
            right.Children.Add(nameBox);
            right.Children.Add(Caption("Template: the edit whose settings the members get"));
            right.Children.Add(template);
            right.Children.Add(Caption("Members"));
            right.Children.Add(scroll);
            right.Children.Add(actions);
            right.Children.Add(status);
            right.Children.Add(Note("The first update gives every member all settings of the template (body sliders, jiggle, physics). After that, Update members sends only what you changed in the template since, so a member you tweaked by itself keeps its other settings. Change the template with its pencil in the list, save it, then Update members. Start builds the changed edits, several at a time."));

            var grid = new Grid();
            grid.ColumnDefinitions.Add(new ColumnDefinition { Width = GridLength.Auto });
            grid.ColumnDefinitions.Add(new ColumnDefinition());
            grid.Children.Add(left);
            Grid.SetColumn(right, 1); grid.Children.Add(right);
            var dialog = Dialog("Groups in " + pack, grid, 800, null);

            Action<Dictionary<string, object>> show = g => {
                nameBox.Text = g != null ? Backend.Text(g, "name") : "";
                string tpl = g != null ? Backend.Text(g, "template") : "";
                template.SelectedItem = template.Items.OfType<ComboBoxItem>().FirstOrDefault(i => (string)i.Tag == tpl);
                var chosen = new HashSet<string>(g != null ? Backend.List(g, "members").Select(m => (string)m) : new string[0]);
                foreach (var pair in editChecks) { pair.Value.IsChecked = chosen.Contains(pair.Key); pair.Value.IsEnabled = pair.Key != tpl; }
                foreach (var box in newChecks) box.IsChecked = false;
                update.IsEnabled = remove.IsEnabled = g != null;
                int waiting = g != null ? Backend.List(g, "waiting").Count() : 0;
                status.Text = g == null ? "" : waiting > 0 ? waiting + " members get the template's settings at the next update." : "Every member has the template's settings.";
            };
            Action fillList = () => {
                list.Items.Clear();
                foreach (var g in groups) list.Items.Add(new ListBoxItem { Content = Plain(Backend.Text(g, "name") + "  (" + Backend.List(g, "members").Count() + ")"), Tag = g });
            };
            fillList();
            list.SelectionChanged += (s, e) => { var item = list.SelectedItem as ListBoxItem; if (item != null) show((Dictionary<string, object>)item.Tag); };
            newGroup.Click += (s, e) => { list.SelectedItem = null; show(null); nameBox.Focus(); };
            template.SelectionChanged += (s, e) => {
                var item = template.SelectedItem as ComboBoxItem;
                foreach (var pair in editChecks) { bool isTemplate = item != null && pair.Key == (string)item.Tag; pair.Value.IsEnabled = !isTemplate; if (isTemplate) pair.Value.IsChecked = false; }
            };

            Func<List<string>, string, Task> act = async (args, keep) => {
                foreach (var b in new[] { save, update, remove, newGroup }) b.IsEnabled = false;
                status.Foreground = Brush("#D6C49C"); status.Text = "Please wait a moment…";
                busy = true; Busy(true);
                try {
                    var result = await Backend.Run(args, line => dialog.Dispatcher.BeginInvoke(new Action(() => status.Text = line)));
                    packInfo = result.ContainsKey("pack") ? result["pack"] as Dictionary<string, object> : packInfo;
                    groups = Backend.List(packInfo, "groups").OfType<Dictionary<string, object>>().ToList();
                    fillList();
                    var again = list.Items.OfType<ListBoxItem>().FirstOrDefault(i => Backend.Text((Dictionary<string, object>)i.Tag, "name") == keep);
                    list.SelectedItem = again; if (again == null) show(null);
                    var changed = Backend.List(result, "changed").Count();
                    var failed = Backend.List(result, "failed").Select(f => (string)f).ToList();
                    status.Foreground = Brush(failed.Count > 0 ? "#F0A79F" : "#A9D6C2");
                    status.Text = args[0] == "group-delete" ? "Group deleted; its edits stay as they are."
                        : (changed > 0 ? changed + " edits changed" + (Backend.Text(result, "settings") != "" ? " (" + Backend.Text(result, "settings") + ")" : "") + ". Start builds them." : "Every member has the template's settings already.")
                        + (failed.Count > 0 ? "  Failed: " + String.Join(", ", failed) + " (details: Settings > Launcher log)" : "");
                } catch (Exception error) {
                    status.Foreground = Brush("#F0A79F"); status.Text = error.Message;
                } finally {
                    busy = false; Busy(false);
                    save.IsEnabled = newGroup.IsEnabled = true;
                    update.IsEnabled = remove.IsEnabled = list.SelectedItem != null;
                }
            };
            save.Click += async (s, e) => {
                var item = template.SelectedItem as ComboBoxItem;
                if (nameBox.Text.Trim() == "" || item == null) { status.Foreground = Brush("#F0A79F"); status.Text = "Give the group a name and choose its template."; return; }
                var args = new List<string> { "group-save", "--name", nameBox.Text.Trim(), "--template", (string)item.Tag };
                var chosen = editChecks.Where(p => p.Value.IsChecked == true && p.Value.IsEnabled).Select(p => p.Key).ToList();
                if (chosen.Count > 0) { args.Add("--mods"); args.AddRange(chosen); }
                var added = newChecks.Where(b => b.IsChecked == true).Select(b => (string)b.Tag).ToList();
                if (added.Count > 0) { args.Add("--add"); args.AddRange(added); }
                await act(args, nameBox.Text.Trim());
            };
            update.Click += async (s, e) => { await act(new List<string> { "group-update", "--name", nameBox.Text.Trim() }, nameBox.Text.Trim()); };
            remove.Click += async (s, e) => {
                if (MessageBox.Show(dialog, "Delete the group " + nameBox.Text.Trim() + "? Its edits stay as they are.", "AP Mod Launcher", MessageBoxButton.YesNo, MessageBoxImage.Question) != MessageBoxResult.Yes) return;
                await act(new List<string> { "group-delete", "--name", nameBox.Text.Trim() }, "");
            };
            if (list.Items.Count > 0) list.SelectedIndex = 0; else show(null);
            if (dialogPreview) { previewDialog = dialog; return; }
            dialog.ShowDialog();
            await Refresh(false);   // changed edits (and new ones) show in the list
        }

        // ------------------------------------------------------------------ change for all
        async Task ShowChangeAll() {
            if (busy) return;
            if (edits.Count == 0) return;
            Dictionary<string, object> spec;
            try { spec = dialogPreview ? Backend.RunNow(new List<string> { "settings-spec" }, null) : await Backend.Run(new List<string> { "settings-spec" }, null); }
            catch (Exception error) { Message("ACTION NEEDED", error.Message); Dot("#F0A79F"); return; }
            var all = Backend.List(spec, "settings").OfType<Dictionary<string, object>>().ToList();

            var picker = new ComboBox { FontSize = 13, Height = 38, MaxDropDownHeight = 420 };
            foreach (var s in all) picker.Items.Add(new ComboBoxItem { Content = Backend.Text(s, "label"), Tag = s, ToolTip = Backend.Text(s, "about") });
            var value = new TextBox { Width = 90, FontSize = 13, Padding = new Thickness(6, 6, 6, 6), VerticalAlignment = VerticalAlignment.Center, Margin = new Thickness(8, 0, 0, 0) };
            var add = new Button { Content = "Add", Padding = new Thickness(12, 5, 12, 5), Margin = new Thickness(8, 0, 0, 0) };
            var range = new TextBlock { FontSize = 11, Foreground = Brush("#93A6B3"), Margin = new Thickness(0, 4, 0, 0), TextWrapping = TextWrapping.Wrap };
            var row = new Grid();
            row.ColumnDefinitions.Add(new ColumnDefinition());
            row.ColumnDefinitions.Add(new ColumnDefinition { Width = GridLength.Auto });
            row.ColumnDefinitions.Add(new ColumnDefinition { Width = GridLength.Auto });
            row.Children.Add(picker);
            Grid.SetColumn(value, 1); row.Children.Add(value);
            Grid.SetColumn(add, 2); row.Children.Add(add);
            var chosenPanel = new StackPanel { Margin = new Thickness(0, 6, 0, 0) };
            var changes = new List<KeyValuePair<Dictionary<string, object>, double>>();

            int tickedCount = edits.Count(e => ticked.Contains(e.Name));
            var onlyTicked = new RadioButton { Content = Plain("The " + tickedCount + " ticked edit" + (tickedCount == 1 ? "" : "s")), IsChecked = tickedCount > 0, IsEnabled = tickedCount > 0, Foreground = Brush("#F0EEE6"), Margin = new Thickness(0, 4, 0, 0), GroupName = "targets" };
            var everyEdit = new RadioButton { Content = Plain((edits.Count == 1 ? "The one edit of " : "All " + edits.Count + " edits of ") + PackName()), IsChecked = tickedCount == 0, Foreground = Brush("#F0EEE6"), Margin = new Thickness(0, 4, 0, 0), GroupName = "targets" };

            Action redraw = null;
            redraw = () => {
                chosenPanel.Children.Clear();
                if (changes.Count == 0) chosenPanel.Children.Add(Note("Nothing chosen yet: pick a setting, type its value and press Add."));
                foreach (var pair in changes.ToList()) {
                    var line = new Grid { Margin = new Thickness(0, 2, 0, 2) };
                    line.ColumnDefinitions.Add(new ColumnDefinition());
                    line.ColumnDefinitions.Add(new ColumnDefinition { Width = GridLength.Auto });
                    line.Children.Add(new TextBlock { Text = Backend.Text(pair.Key, "label") + "  =  " + pair.Value.ToString("0.###", CultureInfo.InvariantCulture), FontSize = 13, Foreground = Brush("#F0EEE6"), VerticalAlignment = VerticalAlignment.Center });
                    var drop = new Button { Content = "Remove", FontSize = 11, Padding = new Thickness(7, 2, 7, 2), Foreground = Brush("#E2CE9F"), Background = Brushes.Transparent, BorderThickness = new Thickness(0) };
                    var current = pair;
                    drop.Click += (s, e) => { changes.Remove(current); redraw(); };
                    Grid.SetColumn(drop, 1); line.Children.Add(drop);
                    chosenPanel.Children.Add(line);
                }
            };
            picker.SelectionChanged += (s, e) => {
                var item = picker.SelectedItem as ComboBoxItem;
                if (item == null) return;
                var s2 = (Dictionary<string, object>)item.Tag;
                range.Text = "From " + Backend.Text(s2, "min") + " to " + Backend.Text(s2, "max") + ". " + Backend.Text(s2, "about");
            };
            add.Click += (s, e) => {
                var item = picker.SelectedItem as ComboBoxItem;
                double number;
                if (item == null || !Double.TryParse(value.Text.Trim().Replace(',', '.'), NumberStyles.Float, CultureInfo.InvariantCulture, out number)) { range.Text = "Choose a setting and type a number (e.g. 0.08)."; return; }
                var setting = (Dictionary<string, object>)item.Tag;
                double low = Convert.ToDouble(setting["min"], CultureInfo.InvariantCulture), high = Convert.ToDouble(setting["max"], CultureInfo.InvariantCulture);
                if (number < low - 1e-9 || number > high + 1e-9) { range.Text = Backend.Text(setting, "label") + " goes from " + Backend.Text(setting, "min") + " to " + Backend.Text(setting, "max") + "."; return; }
                changes.RemoveAll(p => p.Key == setting);
                changes.Add(new KeyValuePair<Dictionary<string, object>, double>(setting, number));
                value.Text = ""; redraw();
            };
            redraw();

            var body = new StackPanel();
            body.Children.Add(Caption("Setting and new value"));
            body.Children.Add(row);
            body.Children.Add(range);
            body.Children.Add(Caption("Will be set"));
            body.Children.Add(chosenPanel);
            body.Children.Add(Caption("In"));
            body.Children.Add(onlyTicked);
            body.Children.Add(everyEdit);
            body.Children.Add(Note("Only these settings change; every other setting of each edit stays as it is. The edits are saved at once (several at a time) and Start builds them. For changes you want to see first, open one edit, change it there, and use Apply to other edits in the editor."));
            var dialog = Dialog("Change for all", body, 560, "Change the edits");
            if (dialogPreview) {   // as if chest damping 0.08 was added
                var sample = all.FirstOrDefault(x => Backend.Text(x, "part") == "chest" && Backend.Text(x, "key") == "damping");
                if (sample != null) { picker.SelectedItem = picker.Items.OfType<ComboBoxItem>().First(i => i.Tag == sample); changes.Add(new KeyValuePair<Dictionary<string, object>, double>(sample, 0.08)); redraw(); }
                previewDialog = dialog; return;
            }
            if (dialog.ShowDialog() != true || changes.Count == 0) return;

            var sliders = new Dictionary<string, object>();
            var physics = new Dictionary<string, object>();
            foreach (var pair in changes) {
                string key = Backend.Text(pair.Key, "key"), part = Backend.Text(pair.Key, "part");
                if (Backend.Text(pair.Key, "section") == "sliders") sliders[key] = pair.Value;
                else {
                    if (!physics.ContainsKey(part)) physics[part] = new Dictionary<string, object>();
                    ((Dictionary<string, object>)physics[part])[key] = pair.Value;
                }
            }
            var payload = new Dictionary<string, object>();
            if (sliders.Count > 0) payload["sliders"] = sliders;
            if (physics.Count > 0) payload["physics"] = physics;
            var targets = (onlyTicked.IsChecked == true ? edits.Where(e => ticked.Contains(e.Name)) : edits).Select(e => e.Name).ToList();
            var args = new List<string> { "change-all", "--mods" };
            args.AddRange(targets);
            await Run("CHANGING " + targets.Count + " EDITS", args, "EDITS CHANGED", new JavaScriptSerializer().Serialize(payload));
        }

        // --preview newpack|groups|changeall: the window's content, for a picture of it.
        public FrameworkElement PreviewDialog(string which) {
            dialogPreview = true;
            if (which == "groups") ShowGroups().Wait();
            else if (which == "changeall") ShowChangeAll().Wait();
            else NewPack().Wait();
            if (previewDialog == null) return null;
            var content = (FrameworkElement)previewDialog.Content;
            previewDialog.Content = null;   // to show it elsewhere
            return content;
        }

        // ------------------------------------------------------------------ small windows
        // A window in the launcher's colours: a title, the content, then OK (if any) and Cancel.
        Window Dialog(string title, UIElement content, double width, string ok) {
            var dialog = new Window { Title = title, Width = width, SizeToContent = SizeToContent.Height, WindowStartupLocation = WindowStartupLocation.CenterOwner, ResizeMode = ResizeMode.NoResize, Background = Brush("#0E1B28"), Foreground = Brush("#F0EEE6"), ShowInTaskbar = false, Icon = Window.Icon };
            if (!dialogPreview) dialog.Owner = Window;   // (--preview: the launcher is not shown)
            try { dialog.Resources.MergedDictionaries.Add(Window.Resources); } catch (InvalidOperationException) { }   // the launcher's button styles
            var root = new StackPanel { Margin = new Thickness(22, 16, 22, 18) };
            root.Children.Add(new TextBlock { Text = title, FontFamily = new FontFamily("Palatino Linotype"), FontSize = 22, Foreground = Brush("#F3E9D4"), Margin = new Thickness(0, 0, 0, 4) });
            root.Children.Add(content);
            var buttons = new StackPanel { Orientation = Orientation.Horizontal, HorizontalAlignment = HorizontalAlignment.Right, Margin = new Thickness(0, 18, 0, 0) };
            if (ok != null) {
                var okButton = new Button { Content = ok, Padding = new Thickness(16, 7, 16, 7), IsDefault = true, BorderBrush = Brush("#E2CE9F") };
                okButton.Click += (s, e) => dialog.DialogResult = true;
                buttons.Children.Add(okButton);
            }
            buttons.Children.Add(new Button { Content = ok != null ? "Cancel" : "Close", Padding = new Thickness(16, 7, 16, 7), Margin = new Thickness(8, 0, 0, 0), IsCancel = true });
            root.Children.Add(buttons);
            dialog.Content = root;
            return dialog;
        }

        // Text exactly as written (a control would take the first _ for a keyboard shortcut).
        static TextBlock Plain(string text) { return new TextBlock { Text = text }; }
        static TextBlock Caption(string text) { return new TextBlock { Text = text, FontSize = 12, Foreground = Brush("#C7C6C0"), Margin = new Thickness(0, 14, 0, 6) }; }
        static TextBlock Note(string text) { return new TextBlock { Text = text, FontSize = 11, Foreground = Brush("#93A6B3"), TextWrapping = TextWrapping.Wrap, Margin = new Thickness(0, 10, 0, 0) }; }
    }
}
