using System;
using System.Diagnostics;
using System.IO;
using System.Net.Sockets;
using System.Windows.Forms;

namespace DesktopPetLauncher
{
    static class Program
    {
        private const string DefaultProjectRoot = @"D:\desktop_pet";

        [STAThread]
        static void Main()
        {
            Application.EnableVisualStyles();

            string projectRoot = ResolveProjectRoot();
            if (string.IsNullOrEmpty(projectRoot))
            {
                MessageBox.Show(
                    "未找到 Desktop Pet 项目目录（缺少 main.py）。\n请将 DesktopPet.exe 放在项目根目录，或确认 D:\\desktop_pet 目录存在。",
                    "Desktop Pet 启动失败",
                    MessageBoxButtons.OK,
                    MessageBoxIcon.Error
                );
                return;
            }

            // 检测是否已有实例在运行（MCP 服务监听 19999 端口）
            if (IsPortOpen("127.0.0.1", 19999, 150))
            {
                MessageBox.Show(
                    "桌宠已经在运行中了！\n如果看不到窗口，请检查任务栏右下角的系统托盘图标。",
                    "Desktop Pet",
                    MessageBoxButtons.OK,
                    MessageBoxIcon.Information
                );
                return;
            }

            string pythonw = Path.Combine(projectRoot, ".desktop_pet", "Scripts", "pythonw.exe");
            if (!File.Exists(pythonw))
            {
                // 回退到 python.exe
                pythonw = Path.Combine(projectRoot, ".desktop_pet", "Scripts", "python.exe");
            }

            if (!File.Exists(pythonw))
            {
                MessageBox.Show(
                    "未找到 Python 虚拟环境：\n" + Path.Combine(projectRoot, ".desktop_pet", "Scripts", "pythonw.exe"),
                    "Desktop Pet 启动失败",
                    MessageBoxButtons.OK,
                    MessageBoxIcon.Error
                );
                return;
            }

            string mainScript = Path.Combine(projectRoot, "main.py");
            string jarPath = Path.Combine(projectRoot, "java-backend", "target", "backend-1.0.0.jar");
            if (!File.Exists(jarPath))
            {
                DialogResult res = MessageBox.Show(
                    "未检测到 Java 后端构建产物 (backend-1.0.0.jar)，聊天等后端功能将不可用。\n是否仍要继续启动前端界面？",
                    "Desktop Pet 提示",
                    MessageBoxButtons.YesNo,
                    MessageBoxIcon.Warning
                );
                if (res != DialogResult.Yes)
                {
                    return;
                }
            }

            try
            {
                var startInfo = new ProcessStartInfo
                {
                    FileName = pythonw,
                    Arguments = "\"" + mainScript + "\"",
                    WorkingDirectory = projectRoot,
                    UseShellExecute = false,
                    CreateNoWindow = true
                };
                Process.Start(startInfo);
            }
            catch (Exception ex)
            {
                MessageBox.Show(
                    "启动 Desktop Pet 失败：\n" + ex.Message,
                    "Desktop Pet 启动失败",
                    MessageBoxButtons.OK,
                    MessageBoxIcon.Error
                );
            }
        }

        private static string ResolveProjectRoot()
        {
            string baseDir = AppDomain.CurrentDomain.BaseDirectory;
            if (File.Exists(Path.Combine(baseDir, "main.py")))
            {
                return baseDir;
            }
            if (File.Exists(Path.Combine(DefaultProjectRoot, "main.py")))
            {
                return DefaultProjectRoot;
            }
            return null;
        }

        private static bool IsPortOpen(string host, int port, int timeoutMs)
        {
            try
            {
                using (var client = new TcpClient())
                {
                    var result = client.BeginConnect(host, port, null, null);
                    bool success = result.AsyncWaitHandle.WaitOne(timeoutMs);
                    if (!success)
                    {
                        return false;
                    }
                    client.EndConnect(result);
                    return true;
                }
            }
            catch
            {
                return false;
            }
        }
    }
}
