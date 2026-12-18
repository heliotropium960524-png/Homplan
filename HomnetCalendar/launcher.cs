// 실행기: exe 하나로 배포하면서도 실행할 때마다 압축을 풀지 않게 한다.
// 내장된 app.zip을 %LOCALAPPDATA%\HomnetCalendar\app\<버전>에 한 번만 풀고, 다음부터는 바로 실행한다.
using System;
using System.Diagnostics;
using System.Drawing;
using System.IO;
using System.IO.Compression;
using System.Reflection;
using System.Windows.Forms;

static class Launcher
{
    const string AppExe = "홈플랜.exe";
    const string Title = "홈플랜(Homplan)";

    [STAThread]
    static int Main()
    {
        try
        {
            var root = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),
                                    "HomnetCalendar", "app");
            var dir = Path.Combine(root, ReadVersion());
            if (!File.Exists(Path.Combine(dir, ".ready")))
                Install(dir);
            var psi = new ProcessStartInfo(Path.Combine(dir, AppExe)) { UseShellExecute = false, WorkingDirectory = dir };
            Process.Start(psi);
            RemoveOldVersions(root, dir);
            return 0;
        }
        catch (Exception e)
        {
            MessageBox.Show("프로그램을 시작하지 못했습니다.\n" + e.Message, Title, MessageBoxButtons.OK, MessageBoxIcon.Error);
            return 1;
        }
    }

    static string ReadVersion()
    {
        using (var s = Assembly.GetExecutingAssembly().GetManifestResourceStream("version.txt"))
        using (var r = new StreamReader(s))
            return r.ReadToEnd().Trim();
    }

    static void Install(string dir)
    {
        var tmp = dir + ".tmp" + Process.GetCurrentProcess().Id;
        using (var splash = new Form())
        using (var label = new Label())
        {
            splash.FormBorderStyle = FormBorderStyle.None;
            splash.StartPosition = FormStartPosition.CenterScreen;
            splash.ClientSize = new Size(420, 96);
            splash.BackColor = ColorTranslator.FromHtml("#006FB4");
            splash.ShowInTaskbar = true;
            splash.Text = Title;
            label.Dock = DockStyle.Fill;
            label.TextAlign = ContentAlignment.MiddleCenter;
            label.ForeColor = Color.White;
            label.Font = new Font("맑은 고딕", 11f);
            label.Text = "처음 실행을 준비하고 있습니다...";
            splash.Controls.Add(label);
            splash.Show();
            splash.Refresh();

            using (var s = Assembly.GetExecutingAssembly().GetManifestResourceStream("app.zip"))
            using (var zip = new ZipArchive(s, ZipArchiveMode.Read))
            {
                int done = 0, total = zip.Entries.Count;
                foreach (var entry in zip.Entries)
                {
                    var path = Path.Combine(tmp, entry.FullName.Replace('/', '\\'));
                    Directory.CreateDirectory(Path.GetDirectoryName(path));
                    if (entry.Name.Length > 0)
                        entry.ExtractToFile(path, true);
                    if (++done % 40 == 0)
                    {
                        label.Text = "처음 실행을 준비하고 있습니다... " + done * 100 / total + "%";
                        label.Refresh();
                        Application.DoEvents();
                    }
                }
            }
        }
        File.WriteAllText(Path.Combine(tmp, ".ready"), "");
        try
        {
            Directory.Move(tmp, dir);
        }
        catch (IOException)  // 동시에 실행한 다른 실행기가 먼저 끝낸 경우
        {
            if (!File.Exists(Path.Combine(dir, ".ready")))
                throw;
            Directory.Delete(tmp, true);
        }
    }

    // 이전 버전 폴더를 지운다. 아직 실행 중인 버전은 건드리지 않는다.
    static void RemoveOldVersions(string root, string current)
    {
        foreach (var old in Directory.GetDirectories(root))
        {
            if (string.Equals(old, current, StringComparison.OrdinalIgnoreCase) || old.Contains(".tmp"))
                continue;
            try
            {
                foreach (var exe in Directory.GetFiles(old, "*.exe"))  // 이전 버전은 exe 이름이 다를 수 있다
                    using (File.Open(exe, FileMode.Open, FileAccess.ReadWrite, FileShare.None)) { }
                Directory.Delete(old, true);
            }
            catch (Exception)
            {
                // 실행 중이거나 지울 수 없으면 다음 실행 때 다시 시도
            }
        }
    }
}
