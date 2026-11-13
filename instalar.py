"""Instalador do Voice Studio. Rode pelo instalar.bat (ele cria o ambiente e chama este arquivo).

Etapas: PyTorch (com GPU NVIDIA quando houver) -> bibliotecas -> modelos de IA -> atalhos.
Pode ser rodado de novo: o que já estiver instalado é pulado e downloads continuam de onde pararam.
"""
import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
PY = sys.executable
TORCH = "2.8.0"
STEPS = 4


def step(n: int, text: str) -> None:
    print(f"\n[{n}/{STEPS}] {text}", flush=True)


def run(*args: str) -> None:
    result = subprocess.run(args, cwd=ROOT)
    if result.returncode != 0:
        raise SystemExit(f"\nFalhou: {' '.join(args)}\nVeja a mensagem acima, corrija e rode o instalar.bat de novo.")


def has_nvidia() -> bool:
    exe = shutil.which("nvidia-smi")
    return bool(exe) and subprocess.run([exe], capture_output=True).returncode == 0


def torch_ready(want_cuda: bool) -> bool:
    code = "import torch, torchaudio, sys; sys.exit(0 if (torch.cuda.is_available() or not %s) else 1)" % want_cuda
    return subprocess.run([PY, "-c", code], capture_output=True, cwd=ROOT).returncode == 0


def make_shortcut(folder: Path) -> None:
    link = folder / "Voice Studio.lnk"
    pythonw = Path(PY).with_name("pythonw.exe")

    def q(value) -> str:  # texto entre aspas simples do PowerShell
        return "'" + str(value).replace("'", "''") + "'"

    script = (
        f"$s = (New-Object -ComObject WScript.Shell).CreateShortcut({q(link)}); "
        f"$s.TargetPath = {q(pythonw)}; $s.Arguments = 'main.py'; $s.WorkingDirectory = {q(ROOT)}; "
        f"$s.IconLocation = {q(ROOT / 'assets' / 'logo.ico')}; $s.Description = 'Voice Studio'; $s.Save()"
    )
    done = subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", script],
                          capture_output=True, text=True)
    print("  atalho:", link if link.exists() else f"não foi possível criar ({done.stderr.strip()[:120]})")


def main() -> None:
    if sys.version_info[:2] not in ((3, 10), (3, 11), (3, 12)):
        raise SystemExit("O Voice Studio precisa do Python 3.10, 3.11 ou 3.12.")
    gpu = has_nvidia()

    step(1, "PyTorch " + ("com aceleração NVIDIA (download de ~3 GB)" if gpu else "para CPU (sem GPU NVIDIA: a geração será lenta)"))
    if torch_ready(gpu):
        print("  já instalado.")
    elif gpu:
        run(PY, "-m", "pip", "install", f"torch=={TORCH}", f"torchaudio=={TORCH}",
            "--index-url", "https://download.pytorch.org/whl/cu128")
    else:
        run(PY, "-m", "pip", "install", f"torch=={TORCH}", f"torchaudio=={TORCH}")

    step(2, "Bibliotecas do aplicativo")
    run(PY, "-m", "pip", "install", "-r", "requirements.txt")

    step(3, "Modelos de IA: voz (~3,3 GB) e transcrição (~1,6 GB)")
    run(PY, "-m", "voicestudio.models")

    step(4, "Atalhos")
    make_shortcut(ROOT)
    desktop = Path(os.path.expandvars(r"%USERPROFILE%\Desktop"))
    if desktop.is_dir() and not os.environ.get("VS_NO_DESKTOP"):
        make_shortcut(desktop)

    print("\nInstalação concluída. Abra pelo atalho “Voice Studio” (na Área de Trabalho ou nesta pasta).")
    if not gpu:
        print("Aviso: nenhuma GPU NVIDIA foi detectada. O app funciona, mas gera áudio bem mais devagar.")


if __name__ == "__main__":
    main()
