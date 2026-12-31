// BandBuzz.exe: starts the app without a .bat file or a console window. It runs gui.py with the Python on this
// PC, so it stays in the BandBuzz folder (use a shortcut to start it from elsewhere).
// Build, from this folder, with the C# compiler that comes with Windows:
//   C:\Windows\Microsoft.NET\Framework64\v4.0.30319\csc.exe /nologo /target:winexe /win32icon:assets\bandbuzz.ico /out:BandBuzz.exe launcher.cs
using System;
using System.ComponentModel;
using System.Diagnostics;
using System.IO;
using System.Reflection;
using System.Windows.Forms;

[assembly: AssemblyTitle("BandBuzz")]
[assembly: AssemblyProduct("BandBuzz")]

static class Launcher
{
    static void Main()
    {
        string folder = AppDomain.CurrentDomain.BaseDirectory;
        string script = Path.Combine(folder, "gui.py");
        if (!File.Exists(script))
        {
            MessageBox.Show("gui.py is not next to BandBuzz.exe.\nKeep the exe in the BandBuzz folder and use a shortcut to start it from elsewhere.", "BandBuzz");
            return;
        }
        try
        {
            var start = new ProcessStartInfo("pythonw.exe", "\"" + script + "\"");
            start.UseShellExecute = false;
            start.WorkingDirectory = folder;
            Process.Start(start);
        }
        catch (Win32Exception)
        {
            MessageBox.Show("Python was not found.\nInstall Python 3.10 or newer and tick \"Add python.exe to PATH\".", "BandBuzz");
        }
    }
}
