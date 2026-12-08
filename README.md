<p align="center">
  <img src="enikk/static/enikk-logo.png" alt="Enikk Logo" width="128" />
</p>

# Enikk

**Open-source Windows Computer Use Agent that works for Any App (GUI or CLI) by Any Model (Vision or Text).**

[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](https://opensource.org/licenses/MIT)
[![Python 3.11+](https://img.shields.io/badge/python-3.11+-blue.svg)](https://www.python.org/downloads/)
[![Platform](https://img.shields.io/badge/platform-Windows%2010%2F11-lightgrey)]()

Enikk is an AI agent that watches your screen, understands what it sees, and operates any desktop application — autonomously. It learns from experience, extracts reusable skills, and gets smarter every time you use it.

Use the built-in agent from the dashboard, or keep Enikk running as a desktop service and let Codex / Claude Code operate your PC through the CLI and Skill.

<p align="center">
  <img src="docs/images/enikk-ww.jpg" alt="Enikk Dashboard" width="1200" />
</p>

---

## ✨ Key Features

### 🧠 Learns from Experience
After each task, Enikk automatically reviews what happened and extracts reusable skills into persistent memory. The agent gets smarter the more you use it.

### 💰 Smart & Cost-efficient
Enikk uses a multi-layer perception system (YOLO + OCR + VLM) that minimizes AI costs. Most operations never need expensive vision models — saving you money.

### ⚡ Zero Code Required
Configure everything through the Web Dashboard. No programming, no scripts, no YAML editing — just point-and-click setup.

### 🖥️ Multi-app Support
Control multiple applications simultaneously. Enikk auto-discovers windows and can switch between apps during a task.

### 📱 Remote Control via IM
Control Enikk from your phone through chat. Send a task via QQ, and Enikk executes it on your PC while you're away.

### 👁️ Fully Observable
Watch every step in the Web Dashboard: screenshots, detected elements, reasoning, and actions. No black boxes — complete transparency.

### 🔒 Local & Private
Runs entirely on your machine. Your data, screenshots, and credentials never leave your computer (except for AI API calls).

---

## 📸 Demo

<p align="center">
  <img src="docs/images/enikk-home-page.jpg" alt="Enikk home screen with built-in agent and desktop service modes" width="1200" />
  <br/>
  <em>Home screen - start a task with the built-in agent, or connect Codex / Claude Code through the desktop service</em>
</p>

<p align="center">


https://github.com/user-attachments/assets/32ca3e94-fdd5-4e8d-b3d2-19222fd437c6



  <em>Model Configuration - Point-and-click setup</em>
</p>

<p align="center">


https://github.com/user-attachments/assets/9ac22c98-672d-4652-9f17-258476152cc2


  <em>IM Configuration - Connect QQ Bot for remote control</em>
</p>

<p align="center">
  <img src="docs/images/netease-music.jpg" alt="Netease Cloud Music" width="1200" />
  <br/>
  <em>Real-world Demo - Enikk controlling Netease Cloud Music</em>
  <br/>
  <a href="https://www.youtube.com/watch?v=oYyria7cMSk">▶ Watch demo on YouTube</a>
</p>

---

## 💬 Community

Join us for questions, feedback, and updates:

<p align="center">
  <a href="https://discord.gg/cck9qWukTg"><img src="docs/images/discord.png" alt="Discord QR Code" width="250" /></a>
  &nbsp;&nbsp;&nbsp;&nbsp;
  <a href="https://qm.qq.com/q/tJT45pTynK"><img src="docs/images/qq-group.png" alt="QQ Group" width="250" /></a>
</p>

<p align="center">
  <a href="https://discord.gg/cck9qWukTg"><b>Discord</b></a>&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;<a href="https://qm.qq.com/q/tJT45pTynK"><b>QQ Group</b></a> (627417852)
</p>

- **Issues**: [Report bugs & request features](https://github.com/gtt116/enikk/issues)

---

## 🏗 Architecture

**Data flow:**
1. **Capture** — Take a screenshot of the target application window
2. **Parse** — YOLO detects UI elements, OCR reads text, results normalized to `[0,1000]` coordinates
3. **Decide** — LLM analyzes structured data and decides what to do
4. **Act** — Click, type, or wait based on the decision

---

## 🚀 Getting Started

### Download and run Enikk on Windows

Choose a package from the **Assets** section of the [latest GitHub release](https://github.com/gtt116/enikk/releases/latest).

#### Windows installer

1. Download `Enikk-<version>-Setup.exe`.
2. Run the downloaded installer, approve the Windows administrator prompt if shown, and follow the setup wizard. To start it from PowerShell, replace `<version>` with the downloaded version and run `Start-Process -FilePath '.\Enikk-<version>-Setup.exe' -Wait` from the download folder.
3. Select **Launch Enikk** on the final page or open **Enikk** from the Start menu.

For an unattended installation or upgrade, run the installer from an administrator PowerShell session. Replace `<version>` with the downloaded version.

```powershell
$log = Join-Path $env:TEMP 'enikk-install.log'
$setup = Start-Process -FilePath '.\Enikk-<version>-Setup.exe' `
    -ArgumentList '/SP-', '/VERYSILENT', '/SUPPRESSMSGBOXES', '/NORESTART',
                  '/LANG=english', "/LOG=`"$log`"" `
    -Wait -PassThru
if ($setup.ExitCode -ne 0) {
    throw "Enikk setup failed with exit code $($setup.ExitCode). See $log."
}
```

Close Enikk before upgrading. If the installed executable is in use, silent setup exits with code `7`. Start Enikk after setup finishes when you are ready to use it.

#### Portable ZIP

1. Download `enikk-v<version>.zip`.
2. Right-click the ZIP, open **Properties**, and select **Unblock** if shown. In PowerShell, use `Unblock-File -LiteralPath '.\enikk-v<version>.zip'` with the downloaded filename.
3. Extract the ZIP and run `enikk.exe` in the extracted folder. See `INSTALL.txt` for details.

> [!IMPORTANT]
> Unblock the ZIP before extracting it. If SmartScreen still appears for the file from GitHub Releases, click **More info** → **Run anyway**.

The dashboard opens in a desktop window when Enikk starts.

### Set up the Enikk CLI Skill for an external agent

Run the agent and Enikk as the same Windows user in the same unlocked desktop session. Keep Enikk running while the agent uses the CLI.

1. Download `enikk-skill.zip` from the same GitHub release as the Enikk package you installed.
2. Extract the entire archive into the agent's personal skills directory. From the folder containing `enikk-skill.zip`, run the following in PowerShell. Use `.claude\skills` in place of `.agents\skills` for Claude Code.

   ```powershell
   $skillRoot = Join-Path $env:USERPROFILE '.agents\skills'
   Expand-Archive -LiteralPath .\enikk-skill.zip -DestinationPath $skillRoot -Force
   Test-Path (Join-Path $skillRoot 'enikk-cli\SKILL.md')
   ```

   The last command should return `True`.
3. Run `windows list` with `enikk-cli.exe` from the same folder as `enikk.exe`. The default installer location is shown below. If you chose a different folder or used the ZIP, use that folder's full path.

   ```powershell
   & "$env:ProgramFiles\Enikk\enikk-cli.exe" windows list
   ```

4. Once the command returns `"ok": true`, give the agent the full path to `enikk-cli.exe` and ask it to “Use the `enikk-cli` skill to find the target window and inspect its screen.” The installed `SKILL.md` provides the commands for that release.

If the skill is missing from the agent, start a new session after extracting it. See [Codex skill locations](https://learn.chatgpt.com/docs/build-skills#where-codex-loads-local-skills) and [Claude Code skill locations](https://code.claude.com/docs/en/skills#where-skills-live).

---

### Connect a local MCP host

Start Enikk in the interactive Windows session where your MCP host runs. Configure the host to launch the same installation's `enikk-cli.exe` with the `mcp` argument. For hosts that use an `mcpServers` configuration object, add this entry and adjust the executable path to your installation.

```json
{
  "mcpServers": {
    "enikk": {
      "command": "C:\\Program Files\\Enikk\\enikk-cli.exe",
      "args": ["mcp"]
    }
  }
}
```

From source, use the project Python executable with `-m enikk mcp`. For a custom Enikk home, pass `--home-dir <path>` before `mcp`.

Call `windows_list` to find a window, then `observe` to get a JPEG and OCR/YOLO detections from the same frame. Use `analyze=false` for a screenshot only or `include_image=false` for detections only. After an uncertain input result, observe the target before issuing another action. [MCP design](spec/enikk-mcp.md)

## 🎮 Supported Applications

Enikk can control **any Windows desktop application**:

| App | Status |
|---|---|
| NIKKE | ✅ Built-in |
| Wuthering Waves | ✅ Built-in |
| Any Windows app | ✅ Custom |

---

## 🛠 For Developers

### Build from Source

```bash
# Install Git LFS first (for model weights)
git lfs install
git clone https://github.com/gtt116/enikk.git
cd enikk
uv venv --seed
uv pip install -e .
enikk
```

### Build Executable

```powershell
# Debug build (with console)
.\build.bat

# Release build (without console)
.\build.bat --release
```

Generated files:
- Debug mode: `dist/enikk-debug/enikk-debug.exe`
- Release mode: `dist/enikk/enikk.exe` and `dist/enikk.zip`

---

## 📦 Dependencies & Credits

Enikk stands on the shoulders of giants:

| Project | License | Role |
|---|---|---|
| [Hermes Agent](https://github.com/NousResearch/hermes-agent) (NousResearch) | MIT | AI Agent framework, tool system, memory, IM Platform |
| [OmniParser](https://github.com/microsoft/OmniParser) (Microsoft) | CC-BY-4.0 | YOLO model weights for UI element detection |
| [RapidOCR](https://github.com/RapidAI/RapidOCR) | Apache 2.0 | ONNX-based Chinese OCR engine |

Enikk's own code is **MIT License** — see [LICENSE](LICENSE).

---

## ⚠️ Disclaimer

This project is intended for **learning and research purposes only**. Do NOT use this project in violation of any laws, game terms of service, or for any illegal purposes. Users bear full responsibility for any consequences arising from the use of this project.

---

## 📄 License

MIT License — see [LICENSE](LICENSE) for details.
