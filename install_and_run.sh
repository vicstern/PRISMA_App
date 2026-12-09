#!/usr/bin/env bash
set -e

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "${SCRIPT_DIR}"

export PATH="/opt/homebrew/bin:/usr/local/bin:/Applications/Ollama.app/Contents/Resources:${HOME}/Applications/Ollama.app/Contents/Resources:/Library/Frameworks/Python.framework/Versions/3.12/bin:/Library/Frameworks/Python.framework/Versions/Current/bin:${PATH}"

MODEL_DIR="models"
FILE_4B="PRISMA-Core-Qwen3.5-4B-HauhauCS-Q4_K_M.gguf"
FILE_9B="PRISMA-Core-Qwen3.5-9B-HauhauCS-Q4_K_M.gguf"
URL_4B="https://huggingface.co/vicstern/PRISMA-Models/resolve/main/${FILE_4B}"
URL_9B="https://huggingface.co/vicstern/PRISMA-Models/resolve/main/${FILE_9B}"
BASE_4B="prisma-engine-4b"
BASE_9B="prisma-engine-9b"
PY_MAC_PKG_URL="https://www.python.org/ftp/python/3.12.10/python-3.12.10-macos11.pkg"

echo "============================================================"
echo "  Aula Viva® — PRISMA™ (Offline Edge-AI Installer & Launcher)"
echo "============================================================"

find_real_python() {
  local cand
  for cand in \
    "$(command -v python3 2>/dev/null || true)" \
    "/Library/Frameworks/Python.framework/Versions/3.12/bin/python3" \
    "/Library/Frameworks/Python.framework/Versions/Current/bin/python3" \
    "/opt/homebrew/bin/python3" \
    "/usr/local/bin/python3"; do
    if [ -n "${cand}" ] && [ -x "${cand}" ]; then
      if "${cand}" -c "import sys, venv; assert sys.version_info >= (3, 9)" >/dev/null 2>&1; then
        echo "${cand}"
        return 0
      fi
    fi
  done
  return 1
}

# --- 1. Verificar / instalar Python 3.9+ ---
PYTHON_BIN="$(find_real_python || true)"
if [ -z "${PYTHON_BIN}" ]; then
  echo ""
  echo "Python 3.9+ was not found on this device (free, open-source)."
  echo "No se encontró Python 3.9+ en este equipo (libre y gratuito)."
  read -r -p "Install Python 3 now? / ¿Instalar Python 3 ahora? [y/n]: " ans_py
  if [[ "${ans_py}" =~ ^[YySs]$ ]]; then
    if [[ "$(uname)" == "Darwin" ]]; then
      TMP_PKG="/tmp/prisma-python3.pkg"
      echo "⬇️  Downloading official Python 3 installer for macOS..."
      if curl -L --fail --progress-bar -o "${TMP_PKG}" "${PY_MAC_PKG_URL}"; then
        echo "📦 Opening macOS installer — follow the on-screen steps (Continue -> Install)..."
        open -W "${TMP_PKG}" || true
        rm -f "${TMP_PKG}"
      else
        echo "⚠️  Could not download automatically. Opening https://www.python.org/downloads/"
        open "https://www.python.org/downloads/" || true
      fi
    else
      if command -v apt-get >/dev/null 2>&1; then
        sudo apt-get update && sudo apt-get install -y python3 python3-venv python3-pip
      elif command -v dnf >/dev/null 2>&1; then
        sudo dnf install -y python3 python3-pip
      elif command -v pacman >/dev/null 2>&1; then
        sudo pacman -Sy --noconfirm python python-pip
      else
        echo "⚠️  Please install Python 3.9+ (with venv) from https://www.python.org/downloads/"
      fi
    fi
    PYTHON_BIN="$(find_real_python || true)"
  fi
fi

if [ -z "${PYTHON_BIN}" ]; then
  echo "❌ Python 3.9+ is required to continue. Install it from https://www.python.org/downloads/ and run this launcher again."
  exit 1
fi
echo "✅ Python detected: $("${PYTHON_BIN}" --version)"

# --- 2. Verificar / instalar Ollama ---
if ! command -v ollama >/dev/null 2>&1; then
  echo ""
  echo "Ollama was not found on this device (free, open-source local AI runtime)."
  echo "No se encontró Ollama en este equipo (motor local de IA libre y gratuito)."
  read -r -p "Install Ollama now? / ¿Instalar Ollama ahora? [y/n]: " ans_ol
  if [[ "${ans_ol}" =~ ^[YySs]$ ]]; then
    echo "⬇️  Installing Ollama from ollama.com..."
    if ! curl -fsSL https://ollama.com/install.sh | sh; then
      echo "⚠️  Automatic installer did not finish. Opening https://ollama.com/download"
      if [[ "$(uname)" == "Darwin" ]]; then
        open "https://ollama.com/download" || true
      fi
    fi
    export PATH="/opt/homebrew/bin:/usr/local/bin:/Applications/Ollama.app/Contents/Resources:${HOME}/Applications/Ollama.app/Contents/Resources:${PATH}"
  fi
fi

if ! command -v ollama >/dev/null 2>&1; then
  echo "❌ Ollama is required to continue. Install it from https://ollama.com/download and run this launcher again."
  exit 1
fi
echo "✅ Ollama detected."

# --- 3. Iniciar servidor local de Ollama ---
if ! curl -sf http://localhost:11434/api/tags >/dev/null 2>&1; then
  echo "⏳ Starting local Ollama server..."
  if [[ "$(uname)" == "Darwin" ]] && [ -d "/Applications/Ollama.app" ]; then
    open -a Ollama || true
  elif [[ "$(uname)" == "Darwin" ]] && [ -d "${HOME}/Applications/Ollama.app" ]; then
    open "${HOME}/Applications/Ollama.app" || true
  else
    nohup ollama serve >/dev/null 2>&1 &
  fi
  for _ in $(seq 1 20); do
    if curl -sf http://localhost:11434/api/tags >/dev/null 2>&1; then
      break
    fi
    sleep 1
  done
fi

# --- 4. Entorno virtual aislado (.venv) ---
if [ ! -d ".venv" ]; then
  echo "📦 Creating isolated Python environment (.venv)..."
  "${PYTHON_BIN}" -m venv .venv
  echo "📦 Installing dependencies (including .docx export)..."
  .venv/bin/pip install --upgrade pip >/dev/null 2>&1 || true
  .venv/bin/pip install -r requirements.txt
else
  if ! .venv/bin/python -c "import docx" >/dev/null 2>&1; then
    echo "📦 Updating Python dependencies..."
    .venv/bin/pip install -r requirements.txt
  fi
fi

detectar_ram_gb() {
  if [[ "$(uname)" == "Darwin" ]]; then
    local bytes
    bytes=$(sysctl -n hw.memsize 2>/dev/null || echo 8589934592)
    echo $(( (bytes + 536870912) / 1073741824 ))
  elif [ -r /proc/meminfo ]; then
    local kb
    kb=$(awk '/MemTotal/ {print $2}' /proc/meminfo)
    echo $(( (kb + 524288) / 1048576 ))
  else
    echo 8
  fi
}

modelo_instalado() {
  ollama list 2>/dev/null | awk 'NR>1 {print $1}' | grep -q "^${1}:"
}

descargar_y_compilar_dual() {
  local base_name="$1"
  local file_name="$2"
  local url="$3"
  local size_lbl="$4"

  mkdir -p "${MODEL_DIR}"
  local full_path="${MODEL_DIR}/${file_name}"

  if [ ! -f "${full_path}" ]; then
    echo "⬇️  Downloading ${file_name} (${size_lbl}) from vicstern/PRISMA-Models..."
    echo "   (Downloaded once; runs 100% offline afterwards.)"
    curl -L --fail --progress-bar -o "${full_path}.part" "${url}"
    mv "${full_path}.part" "${full_path}"
  else
    echo "📁 Local model found: ${full_path}"
  fi

  local tmp_mf=".Modelfile.tmp"
  for lang_suf in es en; do
    local mf_src="Modelfile.${lang_suf}"
    if [ ! -f "${mf_src}" ]; then mf_src="Modelfile"; fi
    local target="${base_name}-${lang_suf}"
    echo "⚙️  Compiling local engine '${target}' in Ollama..."
    awk -v m="FROM ./${full_path}" 'NR==1{print m; next} {print}' "${mf_src}" > "${tmp_mf}"
    ollama create "${target}" -f "${tmp_mf}"
    rm -f "${tmp_mf}"
    echo "✅ Engine '${target}' ready."
  done
}

FORCE_MENU=0
if [[ "$1" == "--models" ]]; then FORCE_MENU=1; fi

HAS_4B=0
if modelo_instalado "${BASE_4B}-es" && modelo_instalado "${BASE_4B}-en"; then HAS_4B=1; fi
HAS_9B=0
if modelo_instalado "${BASE_9B}-es" && modelo_instalado "${BASE_9B}-en"; then HAS_9B=1; fi

if [ "${FORCE_MENU}" -eq 1 ] || { [ "${HAS_4B}" -eq 0 ] && [ "${HAS_9B}" -eq 0 ]; }; then
  RAM_GB="$(detectar_ram_gb)"
  echo ""
  echo "Detected RAM: ${RAM_GB} GB"
  if [ "${RAM_GB}" -lt 16 ]; then
    REC=1
    echo "Recommended: [1] PRISMA 4B (~2.71 GB)"
  else
    REC=2
    echo "Recommended: [2] PRISMA 9B (~5.63 GB)"
  fi
  echo ""
  echo "Choose local engine (compiles ES + EN without duplicating disk space):"
  echo "  [1] PRISMA 4B  (<16 GB RAM · PRISMA-Core Qwen3.5-4B · ~2.71 GB)"
  echo "  [2] PRISMA 9B  (>=16 GB RAM · PRISMA-Core Qwen3.5-9B · ~5.63 GB)"
  echo "  [3] Both       (4B + 9B · ~8.34 GB)"
  echo ""
  read -r -p "Option [1/2/3] (Enter = ${REC}): " CHOICE
  CHOICE="${CHOICE:-$REC}"

  case "${CHOICE}" in
    1) descargar_y_compilar_dual "${BASE_4B}" "${FILE_4B}" "${URL_4B}" "~2.71 GB" ;;
    2) descargar_y_compilar_dual "${BASE_9B}" "${FILE_9B}" "${URL_9B}" "~5.63 GB" ;;
    3)
      descargar_y_compilar_dual "${BASE_4B}" "${FILE_4B}" "${URL_4B}" "~2.71 GB"
      descargar_y_compilar_dual "${BASE_9B}" "${FILE_9B}" "${URL_9B}" "~5.63 GB"
      ;;
    *)
      if [ "${REC}" -eq 1 ]; then
        descargar_y_compilar_dual "${BASE_4B}" "${FILE_4B}" "${URL_4B}" "~2.71 GB"
      else
        descargar_y_compilar_dual "${BASE_9B}" "${FILE_9B}" "${URL_9B}" "~5.63 GB"
      fi
      ;;
  esac
fi

echo ""
echo "🚀 Launching PRISMA™ at http://localhost:8501 ..."
exec .venv/bin/streamlit run app.py
