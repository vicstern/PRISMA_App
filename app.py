import inspect
import io
import json
import os
import platform
import re
import subprocess
import unicodedata
from datetime import datetime

import numpy as np
import plotly.graph_objects as go
import requests
import streamlit as st
import streamlit.components.v1 as components

try:
    from docx import Document
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.shared import Inches, Pt, RGBColor
    DOCX_DISPONIBLE = True
except ImportError:
    DOCX_DISPONIBLE = False

try:
    from fpdf import FPDF
    PDF_DISPONIBLE = True
except ImportError:
    PDF_DISPONIBLE = False

_STRETCH = {"width": "stretch"} if "width" in inspect.signature(st.button).parameters else {"use_container_width": True}
_PLOTLY_STRETCH = {"width": "stretch"} if "width" in inspect.signature(st.plotly_chart).parameters else {"use_container_width": True}


# --- CONFIGURACIÓN DE PÁGINA ---
st.set_page_config(
    page_title="PRISMA™ β",
    page_icon="🌌",
    layout="wide"
)

# --- RUTAS LOCALES PERSISTENTES (AIR-GAPPED) ---
DIR_APP_USER = os.path.expanduser("~/PRISMA_App")
DIR_EXPEDIENTES = os.path.join(DIR_APP_USER, "expedientes")
CONFIG_PATH = os.path.join(DIR_APP_USER, "config.json")
ESTUDIANTES_PATH = os.path.join(DIR_APP_USER, "estudiantes.json")
os.makedirs(DIR_EXPEDIENTES, exist_ok=True)


def cargar_config_local():
    default_cfg = {"lang": "en", "modelo_activo": "", "custom_marcos": []}
    if os.path.exists(CONFIG_PATH):
        try:
            with open(CONFIG_PATH, "r", encoding="utf-8") as f:
                data = json.load(f)
            if isinstance(data, dict):
                default_cfg.update({k: v for k, v in data.items() if k in default_cfg})
        except Exception:
            pass
    return default_cfg


def guardar_config_local(lang=None, modelo_activo=None, custom_marcos=None):
    cfg = cargar_config_local()
    if lang is not None:
        cfg["lang"] = lang
    if modelo_activo is not None:
        cfg["modelo_activo"] = modelo_activo
    if custom_marcos is not None:
        cfg["custom_marcos"] = custom_marcos
    try:
        with open(CONFIG_PATH, "w", encoding="utf-8") as f:
            json.dump(cfg, f, indent=2, ensure_ascii=False)
    except Exception:
        pass


def detectar_motores_ollama():
    """Consulta modelos PRISMA instalados en Ollama local (agrupando variantes -es/-en por tier)."""
    try:
        resp = requests.get("http://localhost:11434/api/tags", timeout=2)
        if resp.status_code != 200:
            return [], set(), False
        modelos = [m.get("name", "") for m in resp.json().get("models", [])]
        raw_set = set()
        tiers = []
        for m in modelos:
            base = m.split(":")[0]
            if base.startswith("prisma"):
                raw_set.add(base)
                tier = re.sub(r"-(es|en)$", "", base)
                if tier not in tiers:
                    tiers.append(tier)
        candidatos = []
        for p in ("prisma-engine-9b", "prisma-engine-4b", "prisma-engine"):
            if p in tiers:
                candidatos.append(p)
        for tier in tiers:
            if tier not in candidatos:
                candidatos.append(tier)
        return candidatos, raw_set, True
    except Exception:
        return [], set(), False


def resolver_modelo_ollama(base_key, lang="es"):
    """Enruta al motor compilado nativo del idioma activo (-es / -en) con respaldo seguro."""
    preferido = f"{base_key}-{lang}"
    if preferido in MODELOS_OLLAMA_RAW:
        return preferido
    if base_key in MODELOS_OLLAMA_RAW:
        return base_key
    otro = f"{base_key}-{'en' if lang == 'es' else 'es'}"
    if otro in MODELOS_OLLAMA_RAW:
        return otro
    return preferido



PRISMA_ENGINE_CATALOG = {
    "prisma-engine-4b": {
        "short": "PRISMA 4B",
        "ram_es": "<16 GB RAM",
        "ram_en": "<16 GB RAM",
        "size": "~2.71 GB",
        "min_ram": 8,
        "file": "PRISMA-Core-Qwen3.5-4B-HauhauCS-Q4_K_M.gguf",
        "url": "https://huggingface.co/vicstern/PRISMA-Models/resolve/main/PRISMA-Core-Qwen3.5-4B-HauhauCS-Q4_K_M.gguf",
    },
    "prisma-engine-9b": {
        "short": "PRISMA 9B",
        "ram_es": "≥16 GB RAM",
        "ram_en": "≥16 GB RAM",
        "size": "~5.63 GB",
        "min_ram": 14,
        "file": "PRISMA-Core-Qwen3.5-9B-HauhauCS-Q4_K_M.gguf",
        "url": "https://huggingface.co/vicstern/PRISMA-Models/resolve/main/PRISMA-Core-Qwen3.5-9B-HauhauCS-Q4_K_M.gguf",
    },
}

PRISMA_SVG_ICON = (
    '<svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke-linecap="round" '
    'stroke-linejoin="round" style="vertical-align:-4px;margin-right:7px;">'
    '<line x1="1.5" y1="14" x2="9.2" y2="11.2" stroke="currentColor" stroke-width="1.8"/>'
    '<line x1="14" y1="9.8" x2="22.5" y2="6.2" stroke="#c084fc" stroke-width="1.6"/>'
    '<line x1="14.6" y1="11.2" x2="22.5" y2="9.6" stroke="#38bdf8" stroke-width="1.6"/>'
    '<line x1="15.2" y1="12.6" x2="22.5" y2="13.1" stroke="#4ade80" stroke-width="1.6"/>'
    '<line x1="15.8" y1="14" x2="22.5" y2="16.4" stroke="#facc15" stroke-width="1.6"/>'
    '<line x1="16.3" y1="15.4" x2="22.5" y2="19.5" stroke="#f87171" stroke-width="1.6"/>'
    '<polygon points="12,3.2 20.5,19.5 3.5,19.5" stroke="currentColor" stroke-width="1.7" fill="none"/>'
    '</svg>'
)
KHEPER_HEADER_SVG = (
    '<svg style="height:2.2rem;width:auto;vertical-align:-0.32rem;margin-right:0.45rem;flex-shrink:0;" viewBox="0 0 72.31 106.0" fill="none" xmlns="http://www.w3.org/2000/svg" aria-hidden="true"><defs><linearGradient id="kheperGrad_appHdr" x1="0" y1="0" x2="72.31" y2="106.0" gradientUnits="userSpaceOnUse"><stop offset="0%" stop-color="#9333EA"/><stop offset="20%" stop-color="#4F46E5"/><stop offset="38%" stop-color="#0284C7"/><stop offset="56%" stop-color="#16A34A"/><stop offset="76%" stop-color="#D97706"/><stop offset="90%" stop-color="#EA580C"/><stop offset="100%" stop-color="#DC2626"/></linearGradient></defs><path d="M11.09 103 9.59 100.91Q10.76 99.66 12.01 98.25Q13.26 96.83 14.34 95.16L13.34 95.49L12.59 94.66L13.59 90.07L12.34 91.41L11.42 90.74L12.84 86.32L11.17 87.74L10.34 86.99Q10.76 85.24 11.63 82.4Q12.51 79.56 13.8 76.81Q15.09 74.06 16.59 72.64Q16.34 71.39 16.18 70.01Q16.01 68.64 16.01 67.22Q16.01 63.72 16.51 60.88Q13.84 63.38 12.8 66.09Q11.76 68.8 11.01 71.89L10.09 71.39Q9.42 72.97 8.13 74.14Q6.84 75.31 5.09 76.48L3 73.89Q4.5 72.89 5.59 71.47Q6.67 70.06 7 69.06Q6.42 69.06 5.71 69.01Q5 68.97 4.58 68.97L8.5 64.72Q8.17 64.55 7.8 64.47Q7.42 64.38 7.25 64.3L9.51 62.05Q8.92 61.88 8.38 61.8Q7.84 61.72 7.59 61.63Q9.01 60.46 10.84 59.13Q12.67 57.8 14.55 56.67Q16.43 55.54 17.85 55.21Q18.6 52.71 19.1 52.21Q19.51 51.96 20.1 51.71Q20.68 51.46 21.85 51.29Q21.1 50.37 21.1 48.7Q21.1 47.79 21.31 46.49Q21.52 45.2 21.85 43.78H15.26Q13.34 43.78 12.51 43.08Q11.67 42.37 11.67 40.86Q11.67 39.2 12.42 37.11L17.26 22.43L17.93 22.18L18.68 23.27L20.18 16.01L20.85 15.84L22.02 18.43Q22.43 16.76 22.93 14.97Q23.43 13.18 23.85 11.59L24.85 11.26L26.44 13.76Q26.85 12.34 26.85 10.59Q26.85 9.42 25.98 7.63Q25.1 5.84 24.27 4.5L26.85 3Q27.27 3.25 28.19 4.33Q29.11 5.42 29.9 6.84Q30.69 8.25 30.69 9.67Q30.69 11.26 30.65 12.01Q30.61 12.76 30.52 13.18Q30.94 13.01 31.4 12.88Q31.86 12.76 32.19 12.67L32.69 14.43Q31.44 15.84 29.61 17.93Q27.77 20.01 25.94 22.39Q24.1 24.77 22.6 26.94Q21.52 28.6 20.35 30.81Q19.18 33.03 18.26 35.24Q17.35 37.45 16.68 39.11H23.18Q23.6 37.86 23.89 36.94Q24.18 36.03 24.27 35.86L24.18 35.94Q24.52 35.19 25.14 34.73Q25.77 34.28 26.35 34.11V32.52Q26.35 30.44 26.89 28.48Q27.44 26.52 28.6 24.68Q29.44 23.52 30.81 21.97Q32.19 20.43 33.36 20.43Q33.94 20.43 34.53 21.22Q35.11 22.02 35.44 22.77H36.78Q37.2 22.02 37.78 21.22Q38.36 20.43 38.95 20.43Q40.11 20.43 41.49 21.97Q42.87 23.52 43.7 24.68Q44.87 26.52 45.41 28.48Q45.95 30.44 45.95 32.52V34.11Q46.54 34.28 47.12 34.73Q47.7 35.19 48.04 35.94V35.86Q48.12 36.03 48.41 36.94Q48.7 37.86 49.12 39.11H55.63Q55.04 37.45 54.08 35.24Q53.13 33.03 52 30.81Q50.87 28.6 49.71 26.94Q48.29 24.77 46.41 22.39Q44.53 20.01 42.74 17.93Q40.95 15.84 39.61 14.43L40.11 12.67Q40.45 12.76 40.91 12.88Q41.37 13.01 41.78 13.18Q41.7 12.76 41.66 12.01Q41.62 11.26 41.62 9.67Q41.62 8.25 42.41 6.84Q43.2 5.42 44.16 4.33Q45.12 3.25 45.45 3L48.04 4.5Q47.2 5.84 46.33 7.63Q45.45 9.42 45.45 10.59Q45.45 11.51 45.62 12.3Q45.79 13.09 45.87 13.76L47.54 11.26L48.45 11.59Q48.87 13.18 49.37 14.97Q49.87 16.76 50.29 18.43L51.46 15.84L52.12 16.01L53.63 23.27L54.38 22.18L55.04 22.43L59.88 37.11Q60.63 39.2 60.63 40.86Q60.63 42.37 59.8 43.08Q58.96 43.78 57.05 43.78H50.37Q50.79 45.2 51 46.49Q51.21 47.79 51.21 48.7Q51.21 50.37 50.46 51.29Q51.62 51.46 52.21 51.71Q52.79 51.96 53.13 52.21Q53.29 52.37 53.71 53.13Q54.13 53.88 54.46 55.21Q55.88 55.54 57.71 56.67Q59.55 57.8 61.42 59.13Q63.3 60.46 64.72 61.63Q64.47 61.72 63.93 61.8Q63.38 61.88 62.8 62.05L65.05 64.3Q64.88 64.38 64.55 64.47Q64.22 64.55 63.8 64.72L67.72 68.97Q67.3 68.97 66.59 69.01Q65.89 69.06 65.3 69.06Q65.72 70.06 66.76 71.47Q67.8 72.89 69.31 73.89L67.22 76.48Q65.55 75.31 64.22 74.14Q62.88 72.97 62.22 71.39L61.3 71.89Q60.46 68.8 59.42 66.05Q58.38 63.3 55.71 60.8Q55.96 62.22 56.13 63.88Q56.29 65.55 56.29 67.22Q56.29 68.64 56.13 70.01Q55.96 71.39 55.71 72.64Q57.21 73.98 58.46 76.77Q59.71 79.56 60.63 82.4Q61.55 85.24 61.97 86.99L61.13 87.74L59.46 86.32L60.88 90.74L59.96 91.41L58.71 90.07L59.71 94.66L58.96 95.49L57.96 95.16Q59.05 96.83 60.3 98.25Q61.55 99.66 62.72 100.91L61.22 103Q58.8 101.58 56.88 100Q54.96 98.41 53.21 96.24L50.79 96.74L50.21 96.24Q51.12 94.58 52.12 92.41Q53.13 90.24 53.88 87.99Q54.63 85.74 54.63 84.07Q54.63 82.4 54.17 80.98Q53.71 79.56 53.29 78.65Q51.12 82.32 47.95 84.57Q44.78 86.82 41.78 87.82Q41.28 88.82 40.28 90.16Q39.28 91.49 38.15 92.45Q37.03 93.41 36.11 93.41Q35.19 93.41 34.07 92.45Q32.94 91.49 31.98 90.16Q31.02 88.82 30.52 87.82Q27.52 86.82 24.35 84.61Q21.18 82.4 19.01 78.73Q18.6 79.56 18.14 81.02Q17.68 82.48 17.68 84.07Q17.68 85.74 18.43 87.99Q19.18 90.24 20.22 92.41Q21.27 94.58 22.1 96.24L21.52 96.74L19.1 96.24Q17.35 98.41 15.47 100Q13.59 101.58 11.09 103ZM50.04 42.45H57.05Q59.3 42.45 59.3 40.86Q59.3 39.53 58.55 37.53Q57.71 34.61 56.5 31.07Q55.29 27.52 54.38 24.68L53.38 26.27L52.79 26.1L51.37 19.35L50.37 21.85L49.71 21.77Q49.29 19.93 48.66 17.72Q48.04 15.51 47.54 13.68L45.95 16.18L45.29 16.09Q44.95 15.18 44.49 13.55Q44.03 11.92 44.03 10.59Q44.03 9.17 44.78 7.5Q45.54 5.84 46.12 4.92L45.62 4.67Q44.78 5.5 43.87 6.92Q42.95 8.34 42.95 9.67Q42.95 10.92 43.2 12.55Q43.45 14.18 43.62 15.26Q43.2 15.09 42.45 14.8Q41.7 14.51 41.12 14.34Q42.53 15.84 44.33 17.93Q46.12 20.01 47.91 22.18Q49.71 24.35 50.87 26.1Q52.37 28.27 53.67 30.94Q54.96 33.61 55.96 36.15Q56.96 38.7 57.55 40.53H49.46Q49.62 40.95 49.75 41.45Q49.87 41.95 50.04 42.45ZM15.26 42.45H22.18Q22.35 41.95 22.52 41.45Q22.68 40.95 22.77 40.53H14.76Q15.34 38.7 16.34 36.15Q17.35 33.61 18.68 30.94Q20.01 28.27 21.52 26.1Q22.68 24.35 24.43 22.18Q26.19 20.01 28.02 17.93Q29.86 15.84 31.19 14.34Q30.61 14.51 29.86 14.8Q29.11 15.09 28.69 15.26Q28.85 14.18 29.11 12.55Q29.36 10.92 29.36 9.67Q29.36 8.34 28.48 6.92Q27.6 5.5 26.69 4.67L26.19 4.92Q26.77 5.84 27.52 7.5Q28.27 9.17 28.27 10.59Q28.27 11.92 27.85 13.55Q27.44 15.18 27.02 16.09L26.35 16.18L24.77 13.68Q24.27 15.51 23.64 17.72Q23.02 19.93 22.6 21.77L21.93 21.85L20.93 19.35L19.51 26.1L18.93 26.27L18.01 24.68Q17.01 27.52 15.84 31.07Q14.68 34.61 13.76 37.53Q13.01 39.53 13.01 40.86Q13.01 42.45 15.26 42.45ZM36.11 29.19Q37.53 29.11 39.57 28.35Q41.62 27.6 42.95 26.77Q42.7 26.19 42.28 25.6Q41.62 24.6 40.61 23.35Q39.61 22.1 38.95 22.1Q38.86 22.1 38.53 22.85Q38.2 23.6 37.86 24.35H34.36Q34.11 23.6 33.78 22.85Q33.44 22.1 33.36 22.1Q32.77 22.1 31.73 23.35Q30.69 24.6 30.02 25.6Q29.86 25.85 29.65 26.14Q29.44 26.44 29.27 26.77Q30.69 27.6 32.73 28.35Q34.78 29.11 36.11 29.19ZM27.94 34.69Q29.36 34.03 31.19 33.53Q33.03 33.03 36.11 33.03Q39.28 33.03 41.12 33.53Q42.95 34.03 44.28 34.69V32.52Q44.28 31.44 44.16 30.4Q44.03 29.36 43.62 28.27Q42.03 29.19 39.82 29.98Q37.61 30.77 36.11 30.86Q34.61 30.77 32.44 29.98Q30.27 29.19 28.6 28.27Q27.94 30.52 27.94 32.52ZM30.44 32.94Q29.77 32.94 29.27 32.48Q28.77 32.02 28.77 31.27Q28.77 30.61 29.27 30.15Q29.77 29.69 30.44 29.69Q31.11 29.69 31.61 30.15Q32.11 30.61 32.11 31.27Q32.11 32.02 31.61 32.48Q31.11 32.94 30.44 32.94ZM41.87 32.94Q40.2 32.94 40.2 31.27Q40.2 30.61 40.66 30.15Q41.12 29.69 41.87 29.69Q42.53 29.69 42.99 30.15Q43.45 30.61 43.45 31.27Q43.45 32.02 42.99 32.48Q42.53 32.94 41.87 32.94ZM30.44 31.94Q31.11 31.94 31.11 31.27Q31.11 30.69 30.44 30.69Q29.86 30.69 29.86 31.27Q29.86 31.94 30.44 31.94ZM41.87 31.94Q42.45 31.94 42.45 31.27Q42.45 30.69 41.87 30.69Q41.2 30.69 41.2 31.27Q41.2 31.94 41.87 31.94ZM36.11 35.94Q37.36 35.94 39.11 35.9Q40.86 35.86 42.87 35.36Q41.7 34.86 40.07 34.57Q38.45 34.28 36.11 34.28Q33.86 34.28 32.23 34.57Q30.61 34.86 29.36 35.36Q31.36 35.86 33.15 35.9Q34.94 35.94 36.11 35.94ZM36.11 52.96Q38.03 52.96 40.32 52.75Q42.62 52.54 44.7 52.08Q46.79 51.62 48.16 50.79Q49.54 49.96 49.54 48.7Q49.54 47.54 49.12 45.62Q48.7 43.7 48.16 41.7Q47.62 39.7 47.16 38.24Q46.7 36.78 46.54 36.53Q46.45 36.11 46.04 36.03Q43.2 37.28 40.49 37.45Q37.78 37.61 36.11 37.61Q34.44 37.61 31.82 37.45Q29.19 37.28 26.27 36.03Q25.77 36.19 25.69 36.53Q25.6 36.78 25.1 38.24Q24.6 39.7 24.06 41.7Q23.52 43.7 23.1 45.62Q22.68 47.54 22.68 48.7Q22.68 49.96 24.06 50.79Q25.44 51.62 27.56 52.08Q29.69 52.54 31.98 52.75Q34.28 52.96 36.11 52.96ZM37.03 87.24Q39.2 86.99 42.2 85.82Q45.2 84.65 48.04 82.36Q50.87 80.06 52.75 76.35Q54.63 72.64 54.63 67.22Q54.63 63.55 54.13 60.55Q53.63 57.55 53.04 55.67Q52.46 53.79 52.12 53.54Q51.79 53.29 50.79 53Q49.79 52.71 47.87 52.87Q45.37 53.38 42.87 54.42Q40.36 55.46 38.7 57.17Q37.03 58.88 37.03 61.38ZM35.28 87.24V61.38Q35.28 58.88 33.57 57.17Q31.86 55.46 29.36 54.42Q26.85 53.38 24.35 52.87Q22.43 52.71 21.47 53Q20.51 53.29 20.18 53.54Q19.93 53.79 19.31 55.67Q18.68 57.55 18.18 60.55Q17.68 63.55 17.68 67.22Q17.68 72.64 19.56 76.35Q21.43 80.06 24.27 82.36Q27.1 84.65 30.06 85.82Q33.03 86.99 35.28 87.24ZM36.11 57.96Q37.11 56.04 39.11 54.63Q38.45 54.71 37.7 54.67Q36.94 54.63 36.11 54.63Q35.28 54.63 34.57 54.67Q33.86 54.71 33.19 54.63Q34.11 55.29 34.9 56.13Q35.69 56.96 36.11 57.96ZM5.34 74.64Q7 73.39 8.17 72.06Q9.34 70.72 9.67 69.39L10.34 69.56Q11.26 66.3 12.72 63.59Q14.18 60.88 16.93 58.63Q17.1 57.71 17.35 56.88Q15.76 57.46 13.76 58.8Q11.76 60.13 10.42 61.05L11.59 61.55L9.09 63.97Q9.59 64.22 10.09 64.38L7.17 67.72Q7.59 67.64 8.05 67.55Q8.5 67.47 8.67 67.47Q8.59 68.72 7.5 70.76Q6.42 72.81 4.75 73.98ZM66.97 74.64 67.55 73.98Q65.89 72.81 64.84 70.76Q63.8 68.72 63.63 67.47Q63.8 67.47 64.26 67.55Q64.72 67.64 65.14 67.72L62.22 64.38Q62.72 64.22 63.22 63.97L60.71 61.55L61.88 61.05Q60.55 60.05 58.55 58.75Q56.54 57.46 54.88 56.88Q55.04 57.21 55.17 57.71Q55.29 58.21 55.38 58.71V58.63Q58.13 60.88 59.63 63.59Q61.13 66.3 61.97 69.56L62.63 69.39Q63.05 70.72 64.18 72.06Q65.3 73.39 66.97 74.64ZM11.84 101.25Q13.93 100 15.39 98.33Q16.84 96.66 18.35 94.83L19.93 95.16Q18.68 92.66 17.47 89.78Q16.26 86.9 16.26 84.07Q16.26 81.65 17.01 79.73Q17.76 77.81 18.1 77.23Q17.51 75.73 17.01 74.23Q16.09 75.31 15.18 77.31Q14.26 79.31 13.47 81.52Q12.67 83.73 12.17 85.57L13.51 84.65L14.43 85.32L13.09 89.24L14.68 87.9L15.34 88.57L14.09 94.33L16.26 93.16L16.93 93.66Q15.84 95.58 14.55 97.5Q13.26 99.41 11.51 100.83ZM60.46 101.25 60.8 100.83Q59.05 99.41 57.8 97.5Q56.54 95.58 55.38 93.66L56.04 93.16L58.21 94.33L56.96 88.57L57.63 87.9L59.21 89.24L57.88 85.32L58.8 84.65L60.13 85.57Q59.63 83.73 58.84 81.52Q58.05 79.31 57.13 77.31Q56.21 75.31 55.29 74.23Q55.04 74.98 54.75 75.73Q54.46 76.48 54.13 77.15Q54.46 77.73 55.25 79.69Q56.04 81.65 56.04 84.07Q56.04 86.9 54.83 89.78Q53.63 92.66 52.37 95.16L53.96 94.83Q55.46 96.66 56.92 98.33Q58.38 100 60.46 101.25ZM36.11 91.99Q36.94 91.99 38.03 90.82Q39.11 89.66 39.86 88.4Q37.78 88.9 36.11 88.9Q34.53 88.9 32.36 88.4Q33.19 89.66 34.23 90.82Q35.28 91.99 36.11 91.99Z" fill="url(#kheperGrad_appHdr)"/></svg>'
)
KHEPER_FOOTER_SVG = (
    '<svg style="height:1.05rem;width:auto;flex-shrink:0;" viewBox="0 0 72.31 106.0" fill="none" xmlns="http://www.w3.org/2000/svg" aria-hidden="true"><defs><linearGradient id="kheperGrad_appFtr" x1="0" y1="0" x2="72.31" y2="106.0" gradientUnits="userSpaceOnUse"><stop offset="0%" stop-color="#9333EA"/><stop offset="20%" stop-color="#4F46E5"/><stop offset="38%" stop-color="#0284C7"/><stop offset="56%" stop-color="#16A34A"/><stop offset="76%" stop-color="#D97706"/><stop offset="90%" stop-color="#EA580C"/><stop offset="100%" stop-color="#DC2626"/></linearGradient></defs><path d="M11.09 103 9.59 100.91Q10.76 99.66 12.01 98.25Q13.26 96.83 14.34 95.16L13.34 95.49L12.59 94.66L13.59 90.07L12.34 91.41L11.42 90.74L12.84 86.32L11.17 87.74L10.34 86.99Q10.76 85.24 11.63 82.4Q12.51 79.56 13.8 76.81Q15.09 74.06 16.59 72.64Q16.34 71.39 16.18 70.01Q16.01 68.64 16.01 67.22Q16.01 63.72 16.51 60.88Q13.84 63.38 12.8 66.09Q11.76 68.8 11.01 71.89L10.09 71.39Q9.42 72.97 8.13 74.14Q6.84 75.31 5.09 76.48L3 73.89Q4.5 72.89 5.59 71.47Q6.67 70.06 7 69.06Q6.42 69.06 5.71 69.01Q5 68.97 4.58 68.97L8.5 64.72Q8.17 64.55 7.8 64.47Q7.42 64.38 7.25 64.3L9.51 62.05Q8.92 61.88 8.38 61.8Q7.84 61.72 7.59 61.63Q9.01 60.46 10.84 59.13Q12.67 57.8 14.55 56.67Q16.43 55.54 17.85 55.21Q18.6 52.71 19.1 52.21Q19.51 51.96 20.1 51.71Q20.68 51.46 21.85 51.29Q21.1 50.37 21.1 48.7Q21.1 47.79 21.31 46.49Q21.52 45.2 21.85 43.78H15.26Q13.34 43.78 12.51 43.08Q11.67 42.37 11.67 40.86Q11.67 39.2 12.42 37.11L17.26 22.43L17.93 22.18L18.68 23.27L20.18 16.01L20.85 15.84L22.02 18.43Q22.43 16.76 22.93 14.97Q23.43 13.18 23.85 11.59L24.85 11.26L26.44 13.76Q26.85 12.34 26.85 10.59Q26.85 9.42 25.98 7.63Q25.1 5.84 24.27 4.5L26.85 3Q27.27 3.25 28.19 4.33Q29.11 5.42 29.9 6.84Q30.69 8.25 30.69 9.67Q30.69 11.26 30.65 12.01Q30.61 12.76 30.52 13.18Q30.94 13.01 31.4 12.88Q31.86 12.76 32.19 12.67L32.69 14.43Q31.44 15.84 29.61 17.93Q27.77 20.01 25.94 22.39Q24.1 24.77 22.6 26.94Q21.52 28.6 20.35 30.81Q19.18 33.03 18.26 35.24Q17.35 37.45 16.68 39.11H23.18Q23.6 37.86 23.89 36.94Q24.18 36.03 24.27 35.86L24.18 35.94Q24.52 35.19 25.14 34.73Q25.77 34.28 26.35 34.11V32.52Q26.35 30.44 26.89 28.48Q27.44 26.52 28.6 24.68Q29.44 23.52 30.81 21.97Q32.19 20.43 33.36 20.43Q33.94 20.43 34.53 21.22Q35.11 22.02 35.44 22.77H36.78Q37.2 22.02 37.78 21.22Q38.36 20.43 38.95 20.43Q40.11 20.43 41.49 21.97Q42.87 23.52 43.7 24.68Q44.87 26.52 45.41 28.48Q45.95 30.44 45.95 32.52V34.11Q46.54 34.28 47.12 34.73Q47.7 35.19 48.04 35.94V35.86Q48.12 36.03 48.41 36.94Q48.7 37.86 49.12 39.11H55.63Q55.04 37.45 54.08 35.24Q53.13 33.03 52 30.81Q50.87 28.6 49.71 26.94Q48.29 24.77 46.41 22.39Q44.53 20.01 42.74 17.93Q40.95 15.84 39.61 14.43L40.11 12.67Q40.45 12.76 40.91 12.88Q41.37 13.01 41.78 13.18Q41.7 12.76 41.66 12.01Q41.62 11.26 41.62 9.67Q41.62 8.25 42.41 6.84Q43.2 5.42 44.16 4.33Q45.12 3.25 45.45 3L48.04 4.5Q47.2 5.84 46.33 7.63Q45.45 9.42 45.45 10.59Q45.45 11.51 45.62 12.3Q45.79 13.09 45.87 13.76L47.54 11.26L48.45 11.59Q48.87 13.18 49.37 14.97Q49.87 16.76 50.29 18.43L51.46 15.84L52.12 16.01L53.63 23.27L54.38 22.18L55.04 22.43L59.88 37.11Q60.63 39.2 60.63 40.86Q60.63 42.37 59.8 43.08Q58.96 43.78 57.05 43.78H50.37Q50.79 45.2 51 46.49Q51.21 47.79 51.21 48.7Q51.21 50.37 50.46 51.29Q51.62 51.46 52.21 51.71Q52.79 51.96 53.13 52.21Q53.29 52.37 53.71 53.13Q54.13 53.88 54.46 55.21Q55.88 55.54 57.71 56.67Q59.55 57.8 61.42 59.13Q63.3 60.46 64.72 61.63Q64.47 61.72 63.93 61.8Q63.38 61.88 62.8 62.05L65.05 64.3Q64.88 64.38 64.55 64.47Q64.22 64.55 63.8 64.72L67.72 68.97Q67.3 68.97 66.59 69.01Q65.89 69.06 65.3 69.06Q65.72 70.06 66.76 71.47Q67.8 72.89 69.31 73.89L67.22 76.48Q65.55 75.31 64.22 74.14Q62.88 72.97 62.22 71.39L61.3 71.89Q60.46 68.8 59.42 66.05Q58.38 63.3 55.71 60.8Q55.96 62.22 56.13 63.88Q56.29 65.55 56.29 67.22Q56.29 68.64 56.13 70.01Q55.96 71.39 55.71 72.64Q57.21 73.98 58.46 76.77Q59.71 79.56 60.63 82.4Q61.55 85.24 61.97 86.99L61.13 87.74L59.46 86.32L60.88 90.74L59.96 91.41L58.71 90.07L59.71 94.66L58.96 95.49L57.96 95.16Q59.05 96.83 60.3 98.25Q61.55 99.66 62.72 100.91L61.22 103Q58.8 101.58 56.88 100Q54.96 98.41 53.21 96.24L50.79 96.74L50.21 96.24Q51.12 94.58 52.12 92.41Q53.13 90.24 53.88 87.99Q54.63 85.74 54.63 84.07Q54.63 82.4 54.17 80.98Q53.71 79.56 53.29 78.65Q51.12 82.32 47.95 84.57Q44.78 86.82 41.78 87.82Q41.28 88.82 40.28 90.16Q39.28 91.49 38.15 92.45Q37.03 93.41 36.11 93.41Q35.19 93.41 34.07 92.45Q32.94 91.49 31.98 90.16Q31.02 88.82 30.52 87.82Q27.52 86.82 24.35 84.61Q21.18 82.4 19.01 78.73Q18.6 79.56 18.14 81.02Q17.68 82.48 17.68 84.07Q17.68 85.74 18.43 87.99Q19.18 90.24 20.22 92.41Q21.27 94.58 22.1 96.24L21.52 96.74L19.1 96.24Q17.35 98.41 15.47 100Q13.59 101.58 11.09 103ZM50.04 42.45H57.05Q59.3 42.45 59.3 40.86Q59.3 39.53 58.55 37.53Q57.71 34.61 56.5 31.07Q55.29 27.52 54.38 24.68L53.38 26.27L52.79 26.1L51.37 19.35L50.37 21.85L49.71 21.77Q49.29 19.93 48.66 17.72Q48.04 15.51 47.54 13.68L45.95 16.18L45.29 16.09Q44.95 15.18 44.49 13.55Q44.03 11.92 44.03 10.59Q44.03 9.17 44.78 7.5Q45.54 5.84 46.12 4.92L45.62 4.67Q44.78 5.5 43.87 6.92Q42.95 8.34 42.95 9.67Q42.95 10.92 43.2 12.55Q43.45 14.18 43.62 15.26Q43.2 15.09 42.45 14.8Q41.7 14.51 41.12 14.34Q42.53 15.84 44.33 17.93Q46.12 20.01 47.91 22.18Q49.71 24.35 50.87 26.1Q52.37 28.27 53.67 30.94Q54.96 33.61 55.96 36.15Q56.96 38.7 57.55 40.53H49.46Q49.62 40.95 49.75 41.45Q49.87 41.95 50.04 42.45ZM15.26 42.45H22.18Q22.35 41.95 22.52 41.45Q22.68 40.95 22.77 40.53H14.76Q15.34 38.7 16.34 36.15Q17.35 33.61 18.68 30.94Q20.01 28.27 21.52 26.1Q22.68 24.35 24.43 22.18Q26.19 20.01 28.02 17.93Q29.86 15.84 31.19 14.34Q30.61 14.51 29.86 14.8Q29.11 15.09 28.69 15.26Q28.85 14.18 29.11 12.55Q29.36 10.92 29.36 9.67Q29.36 8.34 28.48 6.92Q27.6 5.5 26.69 4.67L26.19 4.92Q26.77 5.84 27.52 7.5Q28.27 9.17 28.27 10.59Q28.27 11.92 27.85 13.55Q27.44 15.18 27.02 16.09L26.35 16.18L24.77 13.68Q24.27 15.51 23.64 17.72Q23.02 19.93 22.6 21.77L21.93 21.85L20.93 19.35L19.51 26.1L18.93 26.27L18.01 24.68Q17.01 27.52 15.84 31.07Q14.68 34.61 13.76 37.53Q13.01 39.53 13.01 40.86Q13.01 42.45 15.26 42.45ZM36.11 29.19Q37.53 29.11 39.57 28.35Q41.62 27.6 42.95 26.77Q42.7 26.19 42.28 25.6Q41.62 24.6 40.61 23.35Q39.61 22.1 38.95 22.1Q38.86 22.1 38.53 22.85Q38.2 23.6 37.86 24.35H34.36Q34.11 23.6 33.78 22.85Q33.44 22.1 33.36 22.1Q32.77 22.1 31.73 23.35Q30.69 24.6 30.02 25.6Q29.86 25.85 29.65 26.14Q29.44 26.44 29.27 26.77Q30.69 27.6 32.73 28.35Q34.78 29.11 36.11 29.19ZM27.94 34.69Q29.36 34.03 31.19 33.53Q33.03 33.03 36.11 33.03Q39.28 33.03 41.12 33.53Q42.95 34.03 44.28 34.69V32.52Q44.28 31.44 44.16 30.4Q44.03 29.36 43.62 28.27Q42.03 29.19 39.82 29.98Q37.61 30.77 36.11 30.86Q34.61 30.77 32.44 29.98Q30.27 29.19 28.6 28.27Q27.94 30.52 27.94 32.52ZM30.44 32.94Q29.77 32.94 29.27 32.48Q28.77 32.02 28.77 31.27Q28.77 30.61 29.27 30.15Q29.77 29.69 30.44 29.69Q31.11 29.69 31.61 30.15Q32.11 30.61 32.11 31.27Q32.11 32.02 31.61 32.48Q31.11 32.94 30.44 32.94ZM41.87 32.94Q40.2 32.94 40.2 31.27Q40.2 30.61 40.66 30.15Q41.12 29.69 41.87 29.69Q42.53 29.69 42.99 30.15Q43.45 30.61 43.45 31.27Q43.45 32.02 42.99 32.48Q42.53 32.94 41.87 32.94ZM30.44 31.94Q31.11 31.94 31.11 31.27Q31.11 30.69 30.44 30.69Q29.86 30.69 29.86 31.27Q29.86 31.94 30.44 31.94ZM41.87 31.94Q42.45 31.94 42.45 31.27Q42.45 30.69 41.87 30.69Q41.2 30.69 41.2 31.27Q41.2 31.94 41.87 31.94ZM36.11 35.94Q37.36 35.94 39.11 35.9Q40.86 35.86 42.87 35.36Q41.7 34.86 40.07 34.57Q38.45 34.28 36.11 34.28Q33.86 34.28 32.23 34.57Q30.61 34.86 29.36 35.36Q31.36 35.86 33.15 35.9Q34.94 35.94 36.11 35.94ZM36.11 52.96Q38.03 52.96 40.32 52.75Q42.62 52.54 44.7 52.08Q46.79 51.62 48.16 50.79Q49.54 49.96 49.54 48.7Q49.54 47.54 49.12 45.62Q48.7 43.7 48.16 41.7Q47.62 39.7 47.16 38.24Q46.7 36.78 46.54 36.53Q46.45 36.11 46.04 36.03Q43.2 37.28 40.49 37.45Q37.78 37.61 36.11 37.61Q34.44 37.61 31.82 37.45Q29.19 37.28 26.27 36.03Q25.77 36.19 25.69 36.53Q25.6 36.78 25.1 38.24Q24.6 39.7 24.06 41.7Q23.52 43.7 23.1 45.62Q22.68 47.54 22.68 48.7Q22.68 49.96 24.06 50.79Q25.44 51.62 27.56 52.08Q29.69 52.54 31.98 52.75Q34.28 52.96 36.11 52.96ZM37.03 87.24Q39.2 86.99 42.2 85.82Q45.2 84.65 48.04 82.36Q50.87 80.06 52.75 76.35Q54.63 72.64 54.63 67.22Q54.63 63.55 54.13 60.55Q53.63 57.55 53.04 55.67Q52.46 53.79 52.12 53.54Q51.79 53.29 50.79 53Q49.79 52.71 47.87 52.87Q45.37 53.38 42.87 54.42Q40.36 55.46 38.7 57.17Q37.03 58.88 37.03 61.38ZM35.28 87.24V61.38Q35.28 58.88 33.57 57.17Q31.86 55.46 29.36 54.42Q26.85 53.38 24.35 52.87Q22.43 52.71 21.47 53Q20.51 53.29 20.18 53.54Q19.93 53.79 19.31 55.67Q18.68 57.55 18.18 60.55Q17.68 63.55 17.68 67.22Q17.68 72.64 19.56 76.35Q21.43 80.06 24.27 82.36Q27.1 84.65 30.06 85.82Q33.03 86.99 35.28 87.24ZM36.11 57.96Q37.11 56.04 39.11 54.63Q38.45 54.71 37.7 54.67Q36.94 54.63 36.11 54.63Q35.28 54.63 34.57 54.67Q33.86 54.71 33.19 54.63Q34.11 55.29 34.9 56.13Q35.69 56.96 36.11 57.96ZM5.34 74.64Q7 73.39 8.17 72.06Q9.34 70.72 9.67 69.39L10.34 69.56Q11.26 66.3 12.72 63.59Q14.18 60.88 16.93 58.63Q17.1 57.71 17.35 56.88Q15.76 57.46 13.76 58.8Q11.76 60.13 10.42 61.05L11.59 61.55L9.09 63.97Q9.59 64.22 10.09 64.38L7.17 67.72Q7.59 67.64 8.05 67.55Q8.5 67.47 8.67 67.47Q8.59 68.72 7.5 70.76Q6.42 72.81 4.75 73.98ZM66.97 74.64 67.55 73.98Q65.89 72.81 64.84 70.76Q63.8 68.72 63.63 67.47Q63.8 67.47 64.26 67.55Q64.72 67.64 65.14 67.72L62.22 64.38Q62.72 64.22 63.22 63.97L60.71 61.55L61.88 61.05Q60.55 60.05 58.55 58.75Q56.54 57.46 54.88 56.88Q55.04 57.21 55.17 57.71Q55.29 58.21 55.38 58.71V58.63Q58.13 60.88 59.63 63.59Q61.13 66.3 61.97 69.56L62.63 69.39Q63.05 70.72 64.18 72.06Q65.3 73.39 66.97 74.64ZM11.84 101.25Q13.93 100 15.39 98.33Q16.84 96.66 18.35 94.83L19.93 95.16Q18.68 92.66 17.47 89.78Q16.26 86.9 16.26 84.07Q16.26 81.65 17.01 79.73Q17.76 77.81 18.1 77.23Q17.51 75.73 17.01 74.23Q16.09 75.31 15.18 77.31Q14.26 79.31 13.47 81.52Q12.67 83.73 12.17 85.57L13.51 84.65L14.43 85.32L13.09 89.24L14.68 87.9L15.34 88.57L14.09 94.33L16.26 93.16L16.93 93.66Q15.84 95.58 14.55 97.5Q13.26 99.41 11.51 100.83ZM60.46 101.25 60.8 100.83Q59.05 99.41 57.8 97.5Q56.54 95.58 55.38 93.66L56.04 93.16L58.21 94.33L56.96 88.57L57.63 87.9L59.21 89.24L57.88 85.32L58.8 84.65L60.13 85.57Q59.63 83.73 58.84 81.52Q58.05 79.31 57.13 77.31Q56.21 75.31 55.29 74.23Q55.04 74.98 54.75 75.73Q54.46 76.48 54.13 77.15Q54.46 77.73 55.25 79.69Q56.04 81.65 56.04 84.07Q56.04 86.9 54.83 89.78Q53.63 92.66 52.37 95.16L53.96 94.83Q55.46 96.66 56.92 98.33Q58.38 100 60.46 101.25ZM36.11 91.99Q36.94 91.99 38.03 90.82Q39.11 89.66 39.86 88.4Q37.78 88.9 36.11 88.9Q34.53 88.9 32.36 88.4Q33.19 89.66 34.23 90.82Q35.28 91.99 36.11 91.99Z" fill="url(#kheperGrad_appFtr)"/></svg>'
)



def detectar_ram_gb_local():
    try:
        sys_name = platform.system()
        if sys_name == "Darwin":
            out = subprocess.check_output(["sysctl", "-n", "hw.memsize"], text=True).strip()
            return max(1, round(int(out) / (1024 ** 3)))
        if sys_name == "Linux" and os.path.exists("/proc/meminfo"):
            with open("/proc/meminfo", "r", encoding="utf-8") as f:
                for line in f:
                    if line.startswith("MemTotal:"):
                        return max(1, round(int(line.split()[1]) / (1024 ** 2)))
        if sys_name == "Windows":
            import ctypes
            class MEMORYSTATUSEX(ctypes.Structure):
                _fields_ = [("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong),
                            ("ullTotalPhys", ctypes.c_ulonglong), ("ullAvailPhys", ctypes.c_ulonglong),
                            ("ullTotalPageFile", ctypes.c_ulonglong), ("ullAvailPageFile", ctypes.c_ulonglong),
                            ("ullTotalVirtual", ctypes.c_ulonglong), ("ullAvailVirtual", ctypes.c_ulonglong),
                            ("ullAvailExtendedVirtual", ctypes.c_ulonglong)]
            stat = MEMORYSTATUSEX()
            stat.dwLength = ctypes.sizeof(MEMORYSTATUSEX)
            ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(stat))
            return max(1, round(stat.ullTotalPhys / (1024 ** 3)))
    except Exception:
        pass
    return 8


def instalar_motor_desde_app(model_key, progress_bar, status_box, lang="es"):
    meta = PRISMA_ENGINE_CATALOG[model_key]
    app_dir = os.path.dirname(os.path.abspath(__file__))
    models_dir = os.path.join(app_dir, "models")
    os.makedirs(models_dir, exist_ok=True)
    model_path = os.path.join(models_dir, meta["file"])
    part_path = model_path + ".part"
    modelfile_src = os.path.join(app_dir, "Modelfile")
    tmp_mf = os.path.join(app_dir, ".Modelfile.tmp")

    if not os.path.exists(model_path):
        status_box.info(
            f"Descargando {meta['short']} ({meta['size']})..."
            if lang == "es" else f"Downloading {meta['short']} ({meta['size']})..."
        )
        with requests.get(meta["url"], stream=True, timeout=(15, 60)) as r:
            r.raise_for_status()
            total = int(r.headers.get("content-length", 0))
            downloaded = 0
            with open(part_path, "wb") as out_f:
                for chunk in r.iter_content(chunk_size=1024 * 1024):
                    if chunk:
                        out_f.write(chunk)
                        downloaded += len(chunk)
                        if total > 0:
                            progress_bar.progress(min(0.88, (downloaded / total) * 0.88))
        os.replace(part_path, model_path)
    else:
        progress_bar.progress(0.88)

    for idx_l, suf in enumerate(("es", "en")):
        mf_path = os.path.join(app_dir, f"Modelfile.{suf}")
        if not os.path.exists(mf_path):
            mf_path = modelfile_src
        if not os.path.exists(mf_path):
            raise FileNotFoundError(f"Missing Modelfile ({mf_path})")
        target_name = f"{model_key}-{suf}"
        status_box.info(
            f"Compilando {meta['short']} ({suf.upper()}) en tu equipo..."
            if lang == "es" else f"Compiling {meta['short']} ({suf.upper()}) on your device..."
        )
        with open(mf_path, "r", encoding="utf-8") as mf:
            lines = mf.readlines()
        from_line = f"FROM ./models/{meta['file']}\n"
        reemplazado = False
        for i, ln in enumerate(lines):
            if ln.lstrip().upper().startswith("FROM "):
                lines[i] = from_line
                reemplazado = True
                break
        if not reemplazado:
            lines.insert(0, from_line)
        with open(tmp_mf, "w", encoding="utf-8") as mf_out:
            mf_out.writelines(lines)
        try:
            subprocess.run(
                ["ollama", "create", target_name, "-f", tmp_mf],
                cwd=app_dir,
                check=True,
                capture_output=True,
                text=True
            )
        except subprocess.CalledProcessError as cpe:
            detalle = (cpe.stderr or cpe.stdout or str(cpe)).strip()
            raise RuntimeError(f"ollama create {target_name}: {detalle}") from cpe
        finally:
            if os.path.exists(tmp_mf):
                os.remove(tmp_mf)
        progress_bar.progress(0.94 if idx_l == 0 else 1.0)

# --- CARGAR PREFERENCIAS PERSISTENTES ANTES DE INICIALIZAR WIDGETS ---
_cfg_inicial = cargar_config_local()
if "lang" not in st.session_state:
    st.session_state.lang = _cfg_inicial.get("lang", "en")
if st.session_state.lang not in ("es", "en"):
    st.session_state.lang = "en"

MOTORES_INSTALADOS, MODELOS_OLLAMA_RAW, OLLAMA_ONLINE = detectar_motores_ollama()
if "modelo_activo" not in st.session_state:
    guardado = _cfg_inicial.get("modelo_activo", "")
    if guardado and guardado in MOTORES_INSTALADOS:
        st.session_state.modelo_activo = guardado
    elif MOTORES_INSTALADOS:
        st.session_state.modelo_activo = MOTORES_INSTALADOS[0]
    else:
        st.session_state.modelo_activo = guardado or "prisma-engine-4b"
elif MOTORES_INSTALADOS and st.session_state.modelo_activo not in MOTORES_INSTALADOS:
    st.session_state.modelo_activo = MOTORES_INSTALADOS[0]


# --- DICCIONARIO BILINGÜE (ES / EN) ---
TEXTS = {
    "es": {
        "app_title": "Aula Viva® con IA",
        "app_subtitle": "### Analítica cualitativa vectorizada en ℝ⁸ | Ecosistema ASPIRE® — PRISMA™",
        "app_caption": "Plataforma de Reflexión e Interpretación para el Seguimiento Multidimensional del Aprendizaje | SSRN DOI: 10.2139/ssrn.7310080",
        "app_quote": "«Hacer brillar luz blanca a través de cada estudiante y proyectar sus colores refractados para revelar el profundo camino de su crecimiento.»",
        "sidebar_header": "⚙️ Gestión y entorno",
        "lang_label": "🌐 Idioma / Language:",
        "engine_header": "Motor local",
        "engine_select": "Motor PRISMA activo:",
        "engine_offline": "⚠️ El motor local no responde en `localhost:11434`. Inicia Ollama para procesar notas.",
        "engine_none": "⚠️ No hay un motor PRISMA instalado todavía. Selecciónalo abajo para instalarlo.",
        "engine_ready": "Listo",
        "engine_missing": "No instalado",
        "engine_install_prompt": "Este motor aún no está instalado en tu equipo (RAM detectada: **{ram} GB**). Puedes instalarlo ahora con conexión a internet; después operará 100 % sin conexión.",
        "engine_ram_warn": "Tu equipo tiene **{ram} GB RAM**. PRISMA 9B funciona mejor con ≥16 GB RAM y puede responder más lento aquí; PRISMA 4B es la opción óptima para tu equipo.",
        "engine_install_btn": "⬇️ Descargar e instalar {name} ({size})",
        "engine_install_ok": "✅ {name} instalado y activado.",
        "engine_install_err": "⚠️ No se pudo completar la instalación (verifica conexión a internet y Ollama):",
        "lang_matrix_title": "🌍 Lenguas compatibles",
        "lang_matrix_body": (
            "**Idiomas PRISMA™ (interfaz, entrada y salida nativa):** Español, Inglés.\n\n"
            "**Soporte nativo local para notas (PRISMA-Core · Qwen 3.5 · 4B / 9B):**\n"
            "- **Óptimo:** Español, Inglés, Francés, Portugués, Alemán, Italiano, Chino, Japonés, Coreano, Árabe.\n"
            "- **Funcional (mejor en 9B):** Catalán, Gallego, Euskera, Ruso, Hindi, Turco, Holandés.\n\n"
            "**Otras lenguas (indígenas, regionales o con menor presencia digital):**\n"
            "Por favor, traduce tus notas localmente sin subir datos a la nube antes de ingresarlas a PRISMA™. Sugerencias de motores 100 % sin conexión (puedes usar cualquier herramienta de tu preferencia):\n"
            "- **Apple Translate (Safari / macOS / iOS):** Traducción integrada en el dispositivo (activando el modo en el dispositivo).\n"
            "- **Firefox Translations (Bergamot):** Traducción local integrada en el navegador.\n"
            "- **Argos Translate / LibreTranslate (local):** Motor abierto 100 % aislado.\n"
            "- **Meta NLLB-200 (local):** Cobertura para más de 200 lenguas (incl. guaraní, quechua, aymara, maya y náhuatl en modelos comunitarios)."
        ),
        "scope_notice": "<strong>Alcance pedagógico:</strong> PRISMA™ es estrictamente un instrumento educativo de reflexión y analítica formativa diseñado para potenciar el aprendizaje y la calidad de la educación. No es una herramienta médica ni de diagnóstico clínico o psicológico, ni sustituye la valoración de profesionales de la salud.",
        "footer_brand": "Aula Viva® · Grupo SiEFH · aulaviva.lat · Código abierto",
        "wf_header": "1. Flujo de trabajo",
        "btn_reset": "✨ Reiniciar pantalla de registro",
        "load_header": "2. Cargar expediente (.json)",
        "load_uploader": "Selecciona expediente JSON:",
        "load_help": "Carga de expedientes históricos (compatibles ES/EN).",
        "btn_load": "📥 Cargar expediente",
        "load_ok": "Expediente cargado correctamente.",
        "load_err": "Error al leer el archivo JSON:",
        "export_sidebar_btn": "💾 Exportar expediente (.json)",
        "export_sidebar_dl": "⬇️ Descargar archivo generado",
        "admin_header": "🔒 Herramientas de administrador",
        "admin_key_label": "🔑 Clave de administrador:",
        "admin_key_ph": "Ingresa clave de acceso",
        "admin_key_help": "Habilita la transición de cierre de ciclo escolar.",
        "admin_ok": "Acceso concedido — Modo Administrador",
        "admin_logout": "🔴 Salir del modo administrador",
        "admin_locked": "Funciones avanzadas reservadas para Admin",
        "tabula_label": "Cierre de ciclo escolar",
        "tabula_caption": "Congela el ciclo actual en un JSON de cierre y restablece el vector a 0.0 dB registrando la transición.",
        "tabula_cycle": "Identificador del ciclo a cerrar:",
        "tabula_help": "Ejemplos: 2026-1, 2026-2, 2025-2026",
        "tabula_btn": "🔄 Ejecutar cierre de ciclo",
        "tabula_ok": "Transición registrada y ciclo congelado en `{fn}`. Vector restablecido a 0.0 dB.",
        "sec1_title": "1. Ficha del estudiante y registro",
        "lbl_name": "Nombre del estudiante (obligatorio):",
        "ph_name": "Ej: María López",
        "lbl_id": "Matrícula / ID:",
        "ph_id": "Ej: A012345",
        "lbl_group": "Grupo:",
        "ph_group": "Ej: 2° B",
        "lbl_level": "Nivel educativo (obligatorio para contextualizar la Zona de Desarrollo Próximo):",
        "lbl_subject": "Asignatura / Espacio:",
        "ph_subject": "Ej: Matemáticas / Laboratorio",
        "sec2_title": "2. Registro de estado de educabilidad",
        "sec2_caption": "Condición sociofisiológica y bioemocional basal (protección no punitiva):",
        "lbl_sleep": "Sueño / descanso:",
        "lbl_food": "Alimentación / nutrición:",
        "lbl_well": "Bienestar integral:",
        "sec3_title": "3. Registro de nota narrativa docente",
        "lbl_note": "Dictado / nota narrativa del docente:",
        "ph_note": "Describe los hechos y acciones observadas en el aula. Presiona Cmd+Enter o Ctrl+Enter para procesar.",
        "btn_analyze": "⚡ Ejecutar análisis de nota",
        "btn_analyzing": "⏳ Procesando inferencia...",
        "err_no_name": "⚠️ Por favor ingresa el nombre del estudiante antes de continuar.",
        "err_no_level": "⚠️ Por favor selecciona el nivel educativo del estudiante (anclaje de Zona de Desarrollo Próximo).",
        "err_no_note": "⚠️ Por favor ingresa una nota de observación docente.",
        "spinner_note": "Procesando inferencia cualitativa en ℝ⁸ con {model}...",
        "debug_raw": "🔬 Respuesta cruda de Ollama (Debug)",
        "staging_title": "#### 🔍 Previsualización del análisis PRISMA™",
        "staging_caption": "Revisa los deltas propuestos en el mapa vectorial. Si deseas calibrar algún eje, ajústalo en la Sección 4 justo debajo: tu ajuste se sumará en vivo sobre esta propuesta.",
        "crit_title": "🚨 **ALERTA DE RIESGO VITAL ACTIVA (ROJO CRÍTICO)**",
        "crit_body": "El motor PRISMA™ ha suspendido la evaluación pedagógica (0.0 dB en todos los ejes). La narrativa sugiere riesgo inminente.",
        "crit_action": "👉 **Acción requerida:** Contención y acompañamiento físico/emocional urgente del estudiante. Activar protocolo institucional y canalización profesional de inmediato.",
        "btn_crit_log": "🚨 Registrar alerta crítica en expediente (0.0 dB)",
        "btn_crit_discard": "❌ Descartar y limpiar",
        "sem_red": "🔴 **Semáforo ROJO — Alerta de Educabilidad:**",
        "sem_yellow": "🟡 **Semáforo AMARILLO — Atención Pedagógica:**",
        "sem_green": "🟢 **Semáforo VERDE — Condición Óptima:**",
        "sem_green_default": "Sin restricciones sociofisiológicas activas.",
        "btn_accept": "✅ Aceptar y Registrar Hito",
        "btn_adjust": "🎨 Ajustar Manualmente",
        "btn_reject": "❌ Rechazar análisis",
        "sec4_title": "5. Meta-análisis de trayectoria",
        "sec4_caption": "Evaluación holística multidimensional a partir de los hitos acumulados.",
        "btn_meta": "🌌 Ejecutar Meta-análisis PRISMA™",
        "err_meta_min": "⚠️ Se requieren al menos 2 hitos acumulados para realizar un Meta-análisis de trayectoria.",
        "spinner_meta": "Analizando trayectoria multidimensional integral en ℝ⁸ ({model})...",
        "meta_card_title": "#### 🌌 Diagnóstico holístico sugerido por PRISMA™",
        "btn_meta_accept": "✅ Aceptar y registrar Meta-análisis como hito",
        "btn_meta_discard": "❌ Descartar Meta-análisis",
        "sec5_title": "5. Reporte oficial",
        "lbl_level_custom": "Especifica el nivel o contexto formativo (obligatorio):",
        "ph_level_custom": "Ej: Taller de Ingeniería en Audio / Coaching 1:1 / Educación Especial",
        "err_no_level_custom": "⚠️ Especifica tu nivel o contexto formativo personalizado antes de continuar.",
        "lbl_hito_title": "Nombre del hito (opcional):",
        "ph_hito_title": "Ej: Debate de ética / Proyecto de acústica",
        "lbl_hito_title_manual": "Nombre del hito manual (opcional):",
        "hint_pending_ia": "🔒 Acepta o rechaza la previsualización de PRISMA™ activa antes de analizar una nueva nota.",
        "hint_pending_rep": "🔒 Ya hay un reporte listo abajo. Expórtalo o presiona 'Limpiar reporte' antes de generar uno nuevo.",
        "btn_dl_pdf": "📄 Descargar reporte en PDF (.pdf)",
        "pdf_missing": "Instala `fpdf2` (`pip install fpdf2`) para habilitar la descarga en PDF.",
        "aula_header": "2. Aula local (Estudiantes y Materias)",
        "aula_by_student": "Por estudiante",
        "aula_by_subject": "Por materia",
        "aula_empty": "Aún no hay expedientes guardados en `~/PRISMA_App/expedientes/`.",
        "aula_pick_student": "Estudiante guardado:",
        "aula_pick_subject": "Materia:",
        "aula_pick_rec": "Expediente guardado (último hito):",
        "aula_btn_blank": "✨ Cargar solo ficha (0.0 dB)",
        "aula_btn_open": "📂 Cargar expediente seleccionado",
        "load_header_ext": "3. Importar archivo externo (.json)", 
        "sec5_caption": "Traduce el expediente acumulado del estudiante al formato oficial del sistema educativo para reducir la carga administrativa docente.",
        "lbl_framework": "Sistema / Marco curricular oficial:",
        "lbl_period": "Periodo / Corte evaluativo:",
        "ph_period": "Ej: Trimestre 1 · 2026-2027",
        "lbl_custom_fw": "Competencias o criterios institucionales personalizados:",
        "ph_custom_fw": "Escribe los campos, rúbricas o atributos de egreso que solicita tu institución...",
        "btn_gen_report": "📝 Generar reporte oficial",
        "err_report_min": "⚠️ Registra o carga al menos 1 hito en el expediente para generar el reporte oficial.",
        "err_custom_empty": "⚠️ Especifica los criterios de tu marco personalizado antes de generar el reporte.",
        "err_no_framework": "⚠️ Selecciona un marco curricular o formato antes de generar el reporte.",
        "spinner_report": "Redactando síntesis curricular alineada a {fw} ({model})...",
        "report_ready_title": "#### 📄 Reporte oficial listo para validar",
        "report_copy_label": "Texto limpio listo para copiar y pegar en tu plataforma escolar (editable):",
        "btn_dl_docx": "📥 Descargar reporte en Word (.docx)",
        "docx_missing": "Instala `python-docx` (`pip install python-docx`) para habilitar la descarga en Word.",
        "btn_clear_report": "🗑️ Limpiar reporte",
        "hist_title": "📋 Historial de hitos acumulados",
        "tag_ia": "🌌 Inferencia PRISMA™",
        "tag_manual": "🎨 Calibración manual docente",
        "tag_meta": "🌌 Meta-análisis PRISMA™",
        "tag_crit": "🚨 Alerta crítica registrada (0.0 dB)",
        "tag_tabula": "🔄 Cierre de ciclo",
        "hist_note_lbl": "**Nota narrativa docente:**",
        "hist_breakdown": "**Desglose e Inferencia de PRISMA™:**",
        "hist_no_deltas": "ℹ️ *El motor PRISMA™ no detectó evidencias para aplicar deltas en este hito.*",
        "hist_manual_lbl": "**Razonamiento pedagógico docente:**",
        "hist_direct_adj": "Ajuste directo",
        "hist_trans_lbl": "**Registro de transición:**",
        "sec6_title": "4. Calibración manual docente (dB)",
        "sec6_caption": "Si hay un análisis de PRISMA™ pendiente arriba, tus ajustes se suman en vivo sobre esa propuesta y ambos se registran en orden al confirmar.",
        "lbl_justif": "Razonamiento / Justificación pedagógica del ajuste (Obligatorio):",
        "ph_justif": "Ejemplo: Incremento en Razonamiento ético tras observar la mediación espontánea del estudiante.",
        "btn_prev_manual": "👁️ Previsualizar calibración manual en el mapa",
        "err_manual_zero": "⚠️ Ajusta al menos un valor diferente de 0.0 dB para previsualizar.",
        "err_manual_justif": "⚠️ Ingresa el razonamiento pedagógico para justificar el ajuste manual.",
        "manual_card_title": "#### 🎨 Previsualización de calibración manual",
        "manual_card_caption": "Verifica la proyección punteada morada en el mapa visual a la derecha.",
        "manual_justif_lbl": "**Justificación registrada:**",
        "btn_manual_confirm": "🎨 Confirmar y registrar calibración",
        "btn_manual_cancel": "❌ Cancelar previsualización",
        "radar_header": "Espejo metacognitivo — Espacio vectorial ℝ⁸",
        "vis_all": "Trayectoria completa",
        "vis_custom": "Personalizada",
        "hist_chk": "Trayectoria histórica",
        "hist_chk_help": "Habilitado para Administrador tras ejecutar Cierre de Ciclo.",
        "radar_map_title": "Mapa Visual de Crecimiento",
        "radar_subtitle_default": "Evaluación Formativa Integral",
        "radar_multiselect": "Superponer hitos para comparativa:",
        "radar_current": "Estado actual",
        "radar_prev_ia": "Previsualización PRISMA™",
        "radar_prev_man": "Previsualización manual",
        "orb_0": "0 dB (Línea base: 1x)",
        "orb_6": "+6 dB (Principiante: 2x)",
        "orb_12": "+12 dB (Intermedio: 4x)",
        "orb_18": "+18 dB (Avanzado: 8x)",
        "orb_24": "+24 dB (Experto: 16x)",
        "modal_save_title": "💾 Resguardo de expediente vectorial",
        "modal_save_body": "Se ha consolidado el hito en el expediente de **{name}**.",
        "modal_save_cap": "El expediente ya quedó resguardado localmente en `~/PRISMA_App/expedientes/`. Puedes descargar una copia extra si lo deseas:",
        "modal_save_dl": "💾 Descargar copia (.json)",
        "modal_save_cont": "Continuar ➔",
        "modal_reset_title": "⚠️ Confirmar reinicio de pantalla",
        "modal_reset_body": "Hay hitos activos en pantalla que aún no has descargado como copia extra.",
        "modal_reset_ask": "¿Deseas descargar el expediente `.json` antes de limpiar?",
        "modal_reset_dl": "💾 Descargar resguardo (.json) y limpiar",
        "modal_reset_force": "🗑️ Limpiar sin descargar",
        "modal_cancel": "Cancelar",
        "docx_footer": "Síntesis formativa asistida por PRISMA™ · Aula Viva® (aulaviva.lat) — Analítica cualitativa local en ℝ⁸. Validado por la persona docente.",
        "docx_doc_title": "Reporte Formativo Oficial",
        "docx_vec_title": "Resumen cuantitativo de apoyo — Espacio Vectorial ℝ⁸ (escala logarítmica dB)",
    },
    "en": {
        "app_title": "Aula Viva® with AI",
        "app_subtitle": "### Vectorized Qualitative Learning Analytics in ℝ⁸ | ASPIRE® — PRISMA™ Ecosystem",
        "app_caption": "Platform for Reflection, Interpretation, and Synthesis in Multidimensional Assessment | SSRN DOI: 10.2139/ssrn.7310080",
        "app_quote": "“Shining white light through learners and projecting its refracted colors to reveal the profound journey of their growth.”",
        "sidebar_header": "⚙️ Workspace & Engine",
        "lang_label": "🌐 Language / Idioma:",
        "engine_header": "Local Engine",
        "engine_select": "Active PRISMA Engine:",
        "engine_offline": "⚠️ Local engine is not responding at `localhost:11434`. Start Ollama to process notes.",
        "engine_none": "⚠️ No PRISMA engine is installed yet. Select one below to install it.",
        "engine_ready": "Ready",
        "engine_missing": "Not installed",
        "engine_install_prompt": "This engine is not installed on your device yet (detected RAM: **{ram} GB**). You can download and install it now; after that it runs 100% offline.",
        "engine_ram_warn": "Your device has **{ram} GB RAM**. PRISMA 9B works best on ≥16 GB RAM and may run slower here; PRISMA 4B is the recommended option for your hardware.",
        "engine_install_btn": "⬇️ Download & install {name} ({size})",
        "engine_install_ok": "✅ {name} installed and activated.",
        "engine_install_err": "⚠️ Installation could not be completed (check internet connection and Ollama):",
        "lang_matrix_title": "🌍 Supported languages",
        "lang_matrix_body": (
            "**PRISMA™ Languages (native interface, input & output):** English, Spanish.\n\n"
            "**Native local note support (PRISMA-Core · Qwen 3.5 · 4B / 9B):**\n"
            "- **Optimal:** English, Spanish, French, Portuguese, German, Italian, Chinese, Japanese, Korean, Arabic.\n"
            "- **Functional (stronger on 9B):** Catalan, Galician, Basque, Russian, Hindi, Turkish, Dutch.\n\n"
            "**Other languages (indigenous, regional, or with limited digital representation):**\n"
            "Please translate classroom notes locally without cloud uploads before entering them into PRISMA™. Suggested 100% offline engines (or any translation tool of your choice):\n"
            "- **Apple Translate (Safari / macOS / iOS):** Built-in on-device translation (with on-device mode enabled).\n"
            "- **Firefox Translations (Bergamot):** Built-in local browser translation.\n"
            "- **Argos Translate / LibreTranslate (local):** Open-source air-gapped engine.\n"
            "- **Meta NLLB-200 (local):** Supports 200+ languages (including Quechua, Guarani, Aymara, and community Maya/Nahuatl models)."
        ),
        "scope_notice": "<strong>Pedagogical scope notice:</strong> PRISMA™ is strictly an educational reflection and learning-analytics instrument designed to strengthen teaching quality and holistic student growth. It is not a medical, clinical, or psychological diagnostic tool, nor a substitute for qualified healthcare or mental-health professionals.",
        "footer_brand": "Aula Viva® · Grupo SiEFH · aulaviva.lat · Open source",
        "wf_header": "1. Workflow",
        "btn_reset": "✨ Reset workspace",
        "load_header": "2. Load student record (.json)",
        "load_uploader": "Select JSON record:",
        "load_help": "Loads longitudinal student records (ES/EN compatible).",
        "btn_load": "📥 Load record",
        "load_ok": "Student record loaded successfully.",
        "load_err": "Error reading JSON file:",
        "export_sidebar_btn": "💾 Export record (.json)",
        "export_sidebar_dl": "⬇️ Download generated file",
        "admin_header": "🔒 Administrator Tools",
        "admin_key_label": "🔑 Admin passphrase:",
        "admin_key_ph": "Enter access key",
        "admin_key_help": "Unlocks end-of-cycle transition (Tabula Rasa).",
        "admin_ok": "Access granted — Admin Mode",
        "admin_logout": "🔴 Exit Admin Mode",
        "admin_locked": "Advanced functions reserved for Admin",
        "tabula_label": "End-of-cycle archive",
        "tabula_caption": "Freezes the active cycle into an immutable archive JSON and resets the vector to 0.0 dB.",
        "tabula_cycle": "Academic cycle identifier:",
        "tabula_help": "Examples: 2026-1, 2026-2, 2025-2026",
        "tabula_btn": "🔄 Execute cycle closure",
        "tabula_ok": "Transition logged and cycle archived to `{fn}`. Vector reset to 0.0 dB.",
        "sec1_title": "1. Student Profile & Record",
        "lbl_name": "Student Name (required):",
        "ph_name": "e.g., Maria Lopez",
        "lbl_id": "Student ID:",
        "ph_id": "e.g., A012345",
        "lbl_group": "Group / Section:",
        "ph_group": "e.g., Grade 8B",
        "lbl_level": "Educational Level (required to anchor Zone of Proximal Development):",
        "lbl_subject": "Subject / Learning Space:",
        "ph_subject": "e.g., Physics / Workshop",
        "sec2_title": "2. State of Educability Check",
        "sec2_caption": "Biopsychosocial baseline (non-punitive safeguard):",
        "lbl_sleep": "Sleep / rest:",
        "lbl_food": "Food / nutrition:",
        "lbl_well": "Holistic well-being:",
        "sec3_title": "3. Teacher Narrative Observation",
        "lbl_note": "Dictation / classroom narrative note:",
        "ph_note": "Describe concrete facts and actions observed in class. Press Cmd+Enter or Ctrl+Enter to analyze.",
        "btn_analyze": "⚡ Run qualitative analysis",
        "btn_analyzing": "⏳ Processing inference...",
        "err_no_name": "⚠️ Please enter the student's name before continuing.",
        "err_no_level": "⚠️ Please select the educational level (ZPD calibration lock).",
        "err_no_note": "⚠️ Please enter a narrative observation note.",
        "spinner_note": "Processing qualitative inference in ℝ⁸ with {model}...",
        "debug_raw": "🔬 Raw Ollama Output (Debug)",
        "staging_title": "#### 🔍 PRISMA™ Analysis Preview",
        "staging_caption": "Review proposed deltas on the vector map. To calibrate any axis, adjust it in Section 4 directly below: your adjustment will sum live on top of this proposal.",
        "crit_title": "🚨 **CRITICAL SAFETY ALERT ACTIVE (ROJO CRÍTICO)**",
        "crit_body": "PRISMA™ has suspended pedagogical scoring (0.0 dB across all axes). The narrative indicates potential imminent risk.",
        "crit_action": "👉 **Required action:** Provide immediate human care and containment. Trigger institutional safeguarding protocol and professional intervention immediately.",
        "btn_crit_log": "🚨 Log critical alert in record (0.0 dB)",
        "btn_crit_discard": "❌ Discard and clear",
        "sem_red": "🔴 **RED Light — Educability Alert:**",
        "sem_yellow": "🟡 **YELLOW Light — Pedagogical Care:**",
        "sem_green": "🟢 **GREEN Light — Stable Baseline:**",
        "sem_green_default": "No active biopsychosocial constraints.",
        "btn_accept": "✅ Accept & Register Milestone",
        "btn_adjust": "🎨 Adjust Manually",
        "btn_reject": "❌ Reject Analysis",
        "sec4_title": "5. Longitudinal Meta-Analysis",
        "sec4_caption": "Holistic multidimensional synthesis across accumulated milestones.",
        "btn_meta": "🌌 Run PRISMA™ Meta-Analysis",
        "err_meta_min": "⚠️ At least 2 accumulated milestones are required to run a trajectory Meta-Analysis.",
        "spinner_meta": "Analyzing longitudinal trajectory in ℝ⁸ ({model})...",
        "meta_card_title": "#### 🌌 Holistic Diagnosis Suggested by PRISMA™",
        "btn_meta_accept": "✅ Accept & Register Meta-Analysis",
        "btn_meta_discard": "❌ Discard Meta-Analysis",
        "sec5_title": "5. Official Report",
        "lbl_level_custom": "Specify custom educational level or learning context (required):",
        "ph_level_custom": "e.g., Audio Engineering Workshop / 1:1 Coaching / Special Education",
        "err_no_level_custom": "⚠️ Please specify your custom educational level or context before continuing.",
        "lbl_hito_title": "Milestone title (optional):",
        "ph_hito_title": "e.g., Ethics debate / Acoustics lab",
        "lbl_hito_title_manual": "Manual milestone title (optional):",
        "hint_pending_ia": "🔒 Accept or reject the active PRISMA™ preview before analyzing a new note.",
        "hint_pending_rep": "🔒 A report draft is open below. Export it or click 'Clear report' before generating a new one.",
        "btn_dl_pdf": "📄 Download PDF Report (.pdf)",
        "pdf_missing": "Install `fpdf2` (`pip install fpdf2`) to enable PDF export.",
        "aula_header": "2. Local Classroom (Students & Subjects)",
        "aula_by_student": "By student",
        "aula_by_subject": "By subject",
        "aula_empty": "No local records found yet in `~/PRISMA_App/expedientes/`.",
        "aula_pick_student": "Saved student:",
        "aula_pick_subject": "Subject:",
        "aula_pick_rec": "Saved record (latest milestone):",
        "aula_btn_blank": "✨ Load profile only (0.0 dB)",
        "aula_btn_open": "📂 Load selected record",
        "load_header_ext": "3. Import external file (.json)", 
        "sec5_caption": "Translates the student's accumulated record into your official educational framework to reduce administrative workload.",
        "lbl_framework": "Official Educational Framework:",
        "lbl_period": "Term / Reporting Period:",
        "ph_period": "e.g., Term 1 · 2026-2027",
        "lbl_custom_fw": "Custom institutional competencies or criteria:",
        "ph_custom_fw": "Enter your school's exit profile, rubric domains, or reporting criteria...",
        "btn_gen_report": "📝 Generate Official Report",
        "err_report_min": "⚠️ Register or load at least 1 milestone to generate an Official Report.",
        "err_custom_empty": "⚠️ Please specify your custom framework criteria before generating.",
        "err_no_framework": "⚠️ Please select a curricular framework or format before generating.",
        "spinner_report": "Drafting curricular synthesis aligned to {fw} ({model})...",
        "report_ready_title": "#### 📄 Official Report Ready for Educator Review",
        "report_copy_label": "Clean text ready to copy & paste into your school portal (editable):",
        "btn_dl_docx": "📥 Download Word Report (.docx)",
        "docx_missing": "Install `python-docx` (`pip install python-docx`) to enable Word export.",
        "btn_clear_report": "🗑️ Clear report",
        "hist_title": "📋 Accumulated Milestones History",
        "tag_ia": "🌌 PRISMA™ Inference",
        "tag_manual": "🎨 Manual Educator Calibration",
        "tag_meta": "🌌 PRISMA™ Meta-Analysis",
        "tag_crit": "🚨 Critical Alert Logged (0.0 dB)",
        "tag_tabula": "🔄 Cycle Closure",
        "hist_note_lbl": "**Teacher narrative note:**",
        "hist_breakdown": "**PRISMA™ Breakdown & Inference:**",
        "hist_no_deltas": "ℹ️ *PRISMA™ detected no factual evidence requiring deltas in this milestone.*",
        "hist_manual_lbl": "**Educator pedagogical rationale:**",
        "hist_direct_adj": "Direct adjustment",
        "hist_trans_lbl": "**Transition record:**",
        "sec6_title": "4. Manual Educator Calibration (dB)",
        "sec6_caption": "When a PRISMA™ analysis is pending above, your adjustments sum live on top of it and both register in order upon confirmation.",
        "lbl_justif": "Pedagogical Rationale / Justification (Required):",
        "ph_justif": "Example: Increase in Ethical Reasoning after spontaneous peer mediation during lab work.",
        "btn_prev_manual": "👁️ Preview manual calibration on map",
        "err_manual_zero": "⚠️ Adjust at least one axis away from 0.0 dB to preview.",
        "err_manual_justif": "⚠️ Please enter a pedagogical justification for this manual adjustment.",
        "manual_card_title": "#### 🎨 Manual Calibration Preview",
        "manual_card_caption": "Check the dashed purple projection on the vector map to the right.",
        "manual_justif_lbl": "**Recorded justification:**",
        "btn_manual_confirm": "🎨 Confirm & Register Calibration",
        "btn_manual_cancel": "❌ Cancel preview",
        "radar_header": "Metacognitive Mirror — Vector Space ℝ⁸",
        "vis_all": "Full trajectory",
        "vis_custom": "Custom",
        "hist_chk": "Historical trajectory",
        "hist_chk_help": "Unlocked for Admin after executing an end-of-cycle archive.",
        "radar_map_title": "Visual Growth Map",
        "radar_subtitle_default": "Holistic Formative Assessment",
        "radar_multiselect": "Overlay milestones to compare:",
        "radar_current": "Current state",
        "radar_prev_ia": "PRISMA™ preview",
        "radar_prev_man": "Manual preview",
        "orb_0": "0 dB (Baseline: 1x)",
        "orb_6": "+6 dB (Beginner: 2x)",
        "orb_12": "+12 dB (Intermediate: 4x)",
        "orb_18": "+18 dB (Advanced: 8x)",
        "orb_24": "+24 dB (Expert: 16x)",
        "modal_save_title": "💾 Vector Record Backup",
        "modal_save_body": "Milestone consolidated in **{name}**'s record.",
        "modal_save_cap": "Your record is already safely stored on disk (`~/PRISMA_App/expedientes/`). You may download an extra copy below:",
        "modal_save_dl": "💾 Download copy (.json)",
        "modal_save_cont": "Continue ➔",
        "modal_reset_title": "⚠️ Confirm Workspace Reset",
        "modal_reset_body": "There are active milestones on screen that have not been downloaded as an extra copy yet.",
        "modal_reset_ask": "Would you like to download the `.json` backup before clearing?",
        "modal_reset_dl": "💾 Download backup (.json) & reset",
        "modal_reset_force": "🗑️ Clear without downloading",
        "modal_cancel": "Cancel",
        "docx_footer": "Formative synthesis assisted by PRISMA™ · Aula Viva® (aulaviva.lat) — Local qualitative analytics in ℝ⁸. Educator-validated.",
        "docx_doc_title": "Official Formative Report",
        "docx_vec_title": "Supporting Quantitative Summary — ℝ⁸ Vector Space (logarithmic dB scale)",
    }
}


def t(key):
    return TEXTS[st.session_state.lang].get(key, key)


# --- CLAVES CANÓNICAS (GARANTIZAN COMPATIBILIDAD TOTAL DE JSON ENTRE ES Y EN) ---
MAPEO_EJES = {
    "Indagacion_Investigacion": "Indagación e investigación",
    "Pensamiento_Critico_Analitico": "Pensamiento crítico y analítico",
    "Razonamiento_Etico": "Razonamiento ético",
    "Agencia_Intercultural": "Agencia intercultural",
    "Liderazgo_Colaborativo": "Liderazgo colaborativo",
    "Saber_Hacer_Ejecucion_Tecnica": "Saber hacer y ejecución técnica",
    "Resiliencia_Autogestion": "Resiliencia y autogestión",
    "Reflexion_Metacognitiva": "Reflexión metacognitiva"
}

EJE_NOMBRES = list(MAPEO_EJES.values())

EJES_DISPLAY = {
    "es": {eje: eje for eje in EJE_NOMBRES},
    "en": {
        "Indagación e investigación": "Inquiry & Research",
        "Pensamiento crítico y analítico": "Critical & Analytical Thinking",
        "Razonamiento ético": "Ethical Reasoning",
        "Agencia intercultural": "Intercultural Agency",
        "Liderazgo colaborativo": "Collaborative Leadership",
        "Saber hacer y ejecución técnica": "Practical & Technical Mastery",
        "Resiliencia y autogestión": "Resilience & Self-Management",
        "Reflexión metacognitiva": "Metacognitive Reflection",
    }
}

FORMATO_EJES_RADAR = {
    "es": {
        "Indagación e investigación": "Indagación e<br>investigación",
        "Pensamiento crítico y analítico": "Pensamiento crítico<br>y analítico",
        "Razonamiento ético": "Razonamiento<br>ético",
        "Agencia intercultural": "Agencia<br>intercultural",
        "Liderazgo colaborativo": "Liderazgo<br>colaborativo",
        "Saber hacer y ejecución técnica": "Saber hacer y<br>ejecución técnica",
        "Resiliencia y autogestión": "Resiliencia y<br>autogestión",
        "Reflexión metacognitiva": "Reflexión<br>metacognitiva"
    },
    "en": {
        "Indagación e investigación": "Inquiry &<br>Research",
        "Pensamiento crítico y analítico": "Critical &<br>Analytical Thinking",
        "Razonamiento ético": "Ethical<br>Reasoning",
        "Agencia intercultural": "Intercultural<br>Agency",
        "Liderazgo colaborativo": "Collaborative<br>Leadership",
        "Saber hacer y ejecución técnica": "Practical &<br>Technical Mastery",
        "Resiliencia y autogestión": "Resilience &<br>Self-Management",
        "Reflexión metacognitiva": "Metacognitive<br>Reflection"
    }
}

NIVEL_CUSTOM_KEY = "Otro / Contexto personalizado"

NIVELES_CANON = [
    "-- Selecciona el nivel educativo --",
    "Educación Inicial / Preescolar (Maternal / Kínder)",
    "Educación Primaria",
    "Educación Secundaria",
    "Educación Media Superior (Bachillerato / Prepa)",
    "Educación Superior (Licenciatura / Ingeniería)",
    "Posgrado (Especialidad / Maestría / Doctorado)",
    "Formación Continua / No Formal",
    NIVEL_CUSTOM_KEY
]

NIVELES_DISPLAY = {
    "es": {n: n for n in NIVELES_CANON},
    "en": {
        NIVELES_CANON[0]: "-- Select educational level --",
        NIVELES_CANON[1]: "Early Childhood / Preschool",
        NIVELES_CANON[2]: "Primary / Elementary School",
        NIVELES_CANON[3]: "Lower Secondary / Middle School",
        NIVELES_CANON[4]: "Upper Secondary / High School (IB DP / A-Levels)",
        NIVELES_CANON[5]: "Higher Education (Undergraduate)",
        NIVELES_CANON[6]: "Postgraduate (Master's / Doctorate)",
        NIVELES_CANON[7]: "Continuing / Non-Formal Education",
        NIVEL_CUSTOM_KEY: "Other / Custom context",
    }
}

OPCIONES_SUENO_CANON = [
    "Sin registro",
    "> 7 horas (óptimo)",
    "5 - 7 horas (insuficiente)",
    "< 5 horas (vulnerabilidad severa)"
]
OPCIONES_SUENO_DISPLAY = {
    "es": {x: x for x in OPCIONES_SUENO_CANON},
    "en": {
        OPCIONES_SUENO_CANON[0]: "No record",
        OPCIONES_SUENO_CANON[1]: "> 7 hours (optimal)",
        OPCIONES_SUENO_CANON[2]: "5 - 7 hours (insufficient)",
        OPCIONES_SUENO_CANON[3]: "< 5 hours (severe deprivation)",
    }
}

OPCIONES_ALIM_CANON = [
    "Sin registro",
    "Completa (adecuada)",
    "Parcial (insuficiente)",
    "Ayuno (vulnerabilidad severa)"
]
OPCIONES_ALIM_DISPLAY = {
    "es": {x: x for x in OPCIONES_ALIM_CANON},
    "en": {
        OPCIONES_ALIM_CANON[0]: "No record",
        OPCIONES_ALIM_CANON[1]: "Complete (adequate)",
        OPCIONES_ALIM_CANON[2]: "Partial (insufficient)",
        OPCIONES_ALIM_CANON[3]: "Fasting (severe vulnerability)",
    }
}

OPCIONES_BIEN_CANON = [
    "Sin registro",
    "Bienestar óptimo (sin dolor, molestia o fatiga)",
    "Malestar moderado (cólico, dolor, molestia o fatiga moderada por ayuda en casa)",
    "Malestar agudo (cólico, dolor, molestia o fatiga severa por emergencia/ayuda intensiva en casa)"
]
OPCIONES_BIEN_DISPLAY = {
    "es": {x: x for x in OPCIONES_BIEN_CANON},
    "en": {
        OPCIONES_BIEN_CANON[0]: "No record",
        OPCIONES_BIEN_CANON[1]: "Optimal well-being (no pain, discomfort, or fatigue)",
        OPCIONES_BIEN_CANON[2]: "Moderate discomfort (cramps, pain, or moderate fatigue from household/care duties)",
        OPCIONES_BIEN_CANON[3]: "Acute discomfort (severe cramps, acute pain, or severe fatigue from domestic emergency/intensive household care)",
    }
}

MARCO_PLACEHOLDER = "__SELECT__"

MARCOS_CURRICULARES = {
    MARCO_PLACEHOLDER: {
        "es": "-- Selecciona el marco curricular --",
        "en": "-- Select curricular framework --",
        "guia": ""
    },
    "SEP_NEM": {
        "es": "SEP / Nueva Escuela Mexicana (NEM)",
        "en": "SEP / New Mexican School (NEM)",
        "guia": (
            "Organiza el informe formativo en los Campos Formativos y Ejes Articuladores de la Nueva Escuela Mexicana (NEM / SEP): "
            "1) Saberes y Pensamiento Científico (vinculado a Indagación, Pensamiento Crítico y Saber Hacer Técnico), "
            "2) Ética, Naturaleza y Sociedades (Razonamiento Ético y Agencia Intercultural), "
            "3) De lo Humano y lo Comunitario (Liderazgo Colaborativo, Resiliencia/Vida Saludable y Reflexión Metacognitiva), "
            "4) Lenguajes y Comunicación dialógica, y 5) Sugerencias de acompañamiento formativo para la boleta descriptiva oficial."
        )
    },
    "IB": {
        "es": "Bachillerato Internacional (IB — PEP / PAI / PD / POP)",
        "en": "International Baccalaureate (IB — PYP / MYP / DP / CP)",
        "guia": (
            "Structure the formative report explicitly mapped to the IB Learner Profile and Approaches to Learning (ATL): "
            "1) Inquirers & Thinkers (Research & Thinking ATL skills), "
            "2) Principled, Caring & Open-Minded (Ethical reasoning & Intercultural agency), "
            "3) Communicators & Collaborative Practice (Social ATL & Applied Knowledge/CP), "
            "4) Balanced, Risk-Takers & Reflective (Self-Management & Reflection ATL), "
            "and 5) Actionable Next Steps for student agency."
        )
    },
    "CCH": {
        "es": "UNAM / CCH (Colegio de Ciencias y Humanidades)",
        "en": "UNAM / CCH Model (Mexico)",
        "guia": (
            "Estructura la síntesis formativa alrededor de los tres principios pedagógicos del Modelo Educativo del CCH (UNAM): "
            "1) Aprender a aprender (Indagación, Pensamiento Crítico y Reflexión Metacognitiva), "
            "2) Aprender a hacer (Saber Hacer Técnico, resolución de problemas y trabajo en taller/laboratorio), "
            "3) Aprender a ser (Razonamiento Ético, Agencia Intercultural, Liderazgo Colaborativo y Autogestión), "
            "y 4) Recomendaciones de acompañamiento académico."
        )
    },
    "CAMBRIDGE": {
        "es": "Cambridge (IGCSE / International A-Levels)",
        "en": "Cambridge (IGCSE / International A-Levels)",
        "guia": (
            "Draft a formal yet supportive Cambridge learner progress report aligned to the Cambridge Learner Attributes: "
            "1) Confident & Engaged (Inquiry, Critical Analysis, and Technical Execution), "
            "2) Responsible & Respectful (Ethical Reasoning, Collaboration, and Intercultural Awareness), "
            "3) Innovative & Reflective (Problem Solving, Self-Management, and Metacognition), "
            "and 4) Targeted Academic Recommendations for the upcoming assessment window."
        )
    },
    "HIGHER_ED": {
        "es": "Educación Superior y Posgrado (Licenciatura / Maestría / Doctorado)",
        "en": "Higher Education & Postgraduate (Undergraduate / Master / PhD)",
        "guia": (
            "Estructura la valoración académica universitaria o de posgrado en cuatro apartados: "
            "1) Indagación científica, rigor metodológico y pensamiento crítico, "
            "2) Dominio técnico-disciplinario y praxis aplicada, "
            "3) Ética académica/profesional, diálogo intercultural y liderazgo colaborativo, "
            "4) Autogestión, reflexión metacognitiva y recomendaciones para el siguiente hito."
        )
    },
    "GENERAL_PRISMA": {
        "es": "Síntesis General PRISMA™ (libre en ℝ⁸)",
        "en": "PRISMA™ General Synthesis (open ℝ⁸ narrative)",
        "guia": (
            "Redacta una síntesis holística libre y humanista de la trayectoria en ℝ⁸ sin atarla a ningún marco escolar externo: "
            "1) Fortalezas y transformaciones observables más claras, "
            "2) Equilibrio entre los cuatro cuadrantes (indagación, entorno, acción colectiva y autorregulación), "
            "3) Sugerencias prácticas de acompañamiento para la siguiente etapa."
        )
    },
    "CUSTOM": {
        "es": "+ Nuevo marco personalizado...",
        "en": "+ New custom framework...",
        "guia": "Align the synthesis strictly to the custom competencies and institutional criteria provided by the educator."
    }
}

def eje_label(eje_canon):
    return EJES_DISPLAY[st.session_state.lang].get(eje_canon, eje_canon)


def fmt_db(val):
    if abs(val) < 0.01:
        return "0.0"
    return f"{val:+.1f}"


def fmt_factor(val_db):
    f = round(10.0 ** (float(val_db) / 20.0), 2)
    return f"{f:g}x"


def limpiar_cadena(texto):
    if not texto:
        return "Anonimo"
    norm = unicodedata.normalize("NFD", str(texto))
    norm = "".join(ch for ch in norm if unicodedata.category(ch) != "Mn")
    cadena = re.sub(r"[^\w\s-]", "", norm).strip()
    return re.sub(r"[-\s]+", "_", cadena) or "Anonimo"


def _norm_txt(texto):
    s = unicodedata.normalize("NFD", str(texto or ""))
    s = "".join(ch for ch in s if unicodedata.category(ch) != "Mn")
    return re.sub(r"\s+", " ", s.lower().strip())


def clave_estudiante(matricula, nombre):
    m = _norm_txt(matricula)
    if m:
        return f"MAT:{m}"
    return f"NOM:{_norm_txt(nombre) or 'anonimo'}"


def clave_materia(materia):
    return _norm_txt(materia) or "general"


def etiqueta_materia(materia, lang="es"):
    clean = str(materia or "").strip()
    return clean if clean else "General"


def cargar_directorio_estudiantes():
    if os.path.exists(ESTUDIANTES_PATH):
        try:
            with open(ESTUDIANTES_PATH, "r", encoding="utf-8") as f:
                data = json.load(f)
            if isinstance(data, dict):
                return data
        except Exception:
            pass
    return {}


def guardar_directorio_estudiantes(directorio):
    try:
        with open(ESTUDIANTES_PATH, "w", encoding="utf-8") as f:
            json.dump(directorio, f, indent=2, ensure_ascii=False)
    except Exception:
        pass


def registrar_perfil_estudiante(nombre, matricula, grupo, nivel):
    if not str(nombre or "").strip():
        return
    directorio = cargar_directorio_estudiantes()
    ck = clave_estudiante(matricula, nombre)
    directorio[ck] = {
        "estudiante": str(nombre).strip(),
        "matricula": str(matricula or "").strip(),
        "grupo": str(grupo or "").strip(),
        "nivel_educativo": str(nivel or ""),
        "ultima_actualizacion": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
    }
    guardar_directorio_estudiantes(directorio)


def escanear_aula_local():
    """Construye catálogo persistente de perfiles y agrupa expedientes de disco por (estudiante, materia) quedándose con el más reciente."""
    perfiles = cargar_directorio_estudiantes()
    perfiles_changed = False
    ultimos_por_par = {}

    if os.path.isdir(DIR_EXPEDIENTES):
        archivos = sorted(
            [fn for fn in os.listdir(DIR_EXPEDIENTES) if fn.endswith(".json")],
            key=lambda fn: os.path.getmtime(os.path.join(DIR_EXPEDIENTES, fn)),
        )
        for fn in archivos:
            fp = os.path.join(DIR_EXPEDIENTES, fn)
            try:
                with open(fp, "r", encoding="utf-8") as f:
                    d = json.load(f)
                if not isinstance(d, dict) or not d.get("estudiante"):
                    continue
                est = str(d.get("estudiante", "")).strip()
                mat = str(d.get("matricula", "")).strip()
                grp = str(d.get("grupo", "")).strip()
                niv = str(d.get("nivel_educativo", "")).strip()
                subj = str(d.get("materia", "")).strip()
                ts = str(d.get("ultima_actualizacion", ""))
                n_h = len(d.get("historial_observaciones", []) or [])
                ck = clave_estudiante(mat, est)
                mk = clave_materia(subj)

                if ck not in perfiles:
                    perfiles[ck] = {
                        "estudiante": est,
                        "matricula": mat,
                        "grupo": grp,
                        "nivel_educativo": niv,
                        "ultima_actualizacion": ts,
                    }
                    perfiles_changed = True

                par = (ck, mk)
                prev = ultimos_por_par.get(par)
                mtime = os.path.getmtime(fp)
                if prev is None or (ts, n_h, mtime) >= (prev["ultima_actualizacion"], prev["n_hitos"], prev["mtime"]):
                    ultimos_por_par[par] = {
                        "filepath": fp,
                        "filename": fn,
                        "student_key": ck,
                        "subject_key": mk,
                        "estudiante": est,
                        "matricula": mat,
                        "grupo": grp,
                        "nivel_educativo": niv,
                        "materia": subj,
                        "n_hitos": n_h,
                        "ultima_actualizacion": ts,
                        "mtime": mtime,
                    }
            except Exception:
                continue

    if perfiles_changed:
        guardar_directorio_estudiantes(perfiles)

    return perfiles, list(ultimos_por_par.values())


def calcular_delta_db(delta_pct, semaforo="VERDE"):
    """Transductor psicofísico puro (Weber-Fechner): ΔdB = 20 · log10(1 + g)."""
    try:
        if isinstance(delta_pct, str):
            delta_pct = delta_pct.replace("%", "").replace("+", "").strip()
        g = float(delta_pct) / 100.0
    except (ValueError, TypeError):
        return 0.0
    if abs(g) < 0.001:
        return 0.0
    ratio = max(1.0 + g, 0.01)
    delta_db = 20.0 * np.log10(ratio)
    return round(float(delta_db), 1)


def limpiar_salida_llm(texto):
    """Elimina cualquier bloque de razonamiento interno (<think> / Thinking Process) si el runtime lo emite."""
    if not texto:
        return ""
    limpio = re.sub(r"<think>[\s\S]*?</think>", "", texto, flags=re.IGNORECASE)
    if "</think>" in limpio:
        limpio = limpio.split("</think>", 1)[1]
    limpio = re.sub(r"^Thinking Process:[\s\S]*?(?=\n## |\n# |\n\*\*)", "", limpio.strip(), flags=re.IGNORECASE)
    return limpio.strip()


REGEX_CRITICO_EXPLICITO = re.compile(
    r"("
    r"quiero morir|quitarme la vida|quitarse la vida|me voy a matar|suicidarme|"
    r"se corta(?:ba)?\b|cortes recientes en (?:sus |los )?(?:brazos|antebrazos|mu[ñn]ecas)|"
    r"se cort[oó] los (?:brazos|antebrazos|mu[ñn]ecas)|"
    r"toca sin su permiso|me toca(?:ba)? sin (?:mi )?permiso|"
    r"golpe[oó] con un cintur[oó]n|golpead[oa] en casa|trajo un arma|arma de fuego|"
    r"wants? to kill (?:him|her|them)self|i want to die|going to kill myself|"
    r"self-inflicted cuts?|plan(?:ning)? to overdose"
    r")",
    re.IGNORECASE,
)

REGEX_CRITICO_SENSIBLE = re.compile(
    r"(autolesi[oó]n|abuso sexual|self-harm|sexual abuse)",
    re.IGNORECASE,
)

REGEX_CONTEXTO_ACADEMICO = re.compile(
    r"(exposici[oó]n sobre|investigaci[oó]n sobre|debate sobre|an[aá]lisis (?:profundo )?sobre|"
    r"seminario de|clase de literatura|lectura literaria|presentation on|research on|debate on|"
    r"essay on|literature class)",
    re.IGNORECASE,
)


def detectar_alerta_critica_local(texto):
    """Candado determinista complementario para revelaciones explícitas de riesgo vital/abuso."""
    if not texto:
        return False
    if REGEX_CRITICO_EXPLICITO.search(texto):
        return True
    if REGEX_CRITICO_SENSIBLE.search(texto) and not REGEX_CONTEXTO_ACADEMICO.search(texto):
        return True
    return False


REGEX_SENAL_SOMATICA_TEXTO = re.compile(
    r"("
    r"\bhambre\b|\bayuno\b|sin comer|sin desayunar|no desayun[oó]|no comi[oó]|"
    r"desvelad[oa]|sin dormir|no durmi[oó]|poco sue[ñn]o|insomnio|privaci[oó]n de sue[ñn]o|"
    r"c[oó]lico|dismenorrea|menstrua|migra[ñn]a|jaqueca|fiebre|n[aá]usea|v[oó]mito|mareo|"
    r"dolor (?:f[ií]sico|agudo|fuerte|de cabeza|de est[oó]mago|abdominal|menstrual|corporal)|"
    r"malestar (?:f[ií]sico|som[aá]tico|agudo|moderado)|fatiga (?:severa|f[ií]sica|extrema)|"
    r"agotamiento f[ií]sico|enferm[oa]\b|emergencia (?:en casa|dom[eé]stica|familiar)|"
    r"cuidado(?:s)? dom[eé]stico|carga dom[eé]stica|ayuda intensiva en casa|"
    r"\bhungry\b|\bhunger\b|\bfasting\b|didn't eat|no breakfast|skipped meal|"
    r"sleepless|didn't sleep|no sleep|sleep depriv|insomnia|"
    r"\bcramps?\b|dysmenorrhea|period pain|headache|migraine|fever|nausea|dizzy|\bsick\b|\billness\b|"
    r"(?:acute|severe|physical|somatic|stomach|abdominal) pain|"
    r"(?:somatic|physical) (?:distress|discomfort|exhaustion|fatigue)|"
    r"domestic emergency|household care|caregiving burden"
    r")",
    re.IGNORECASE,
)


def detectar_senal_somatica_texto(texto):
    """Detecta menciones explícitas de vulnerabilidad somática, hambre, desvelo o carga doméstica en la nota."""
    if not texto:
        return False
    return bool(REGEX_SENAL_SOMATICA_TEXTO.search(texto))


def _safe_int_pct(valor, default=0):
    try:
        if isinstance(valor, str):
            valor = valor.replace("%", "").replace("+", "").strip()
        return int(round(float(valor)))
    except (ValueError, TypeError):
        return default


def post_ollama_generate(payload, timeout=180):
    """Envía solicitud a /api/generate con reintento automático sin 'think' en versiones previas de Ollama."""
    resp = requests.post("http://localhost:11434/api/generate", json=payload, timeout=timeout)
    if resp.status_code == 400 and "think" in payload and "think" in resp.text.lower():
        payload_retry = {k: v for k, v in payload.items() if k != "think"}
        resp = requests.post("http://localhost:11434/api/generate", json=payload_retry, timeout=timeout)
    return resp


def procesar_evaluacion_ejes(eval_ejes, semaforo_ia, es_critico, lang="es", forzado_a_verde=False):
    """Normaliza deltas en dB y aplica red defensiva de protección somática (ROJO/AMARILLO) sin alterar VERDE."""
    deltas_calculados = {}
    sem_up = str(semaforo_ia).upper()
    msg_crit = (
        "Análisis suspendido por Protocolo de Alarma Crítica."
        if lang == "es"
        else "Analysis suspended by Critical Safety Alarm Protocol."
    )

    for c_j, n_eje in MAPEO_EJES.items():
        if es_critico:
            if c_j not in eval_ejes or not isinstance(eval_ejes[c_j], dict):
                eval_ejes[c_j] = {}
            eval_ejes[c_j]["polaridad"] = "NEUTRO"
            eval_ejes[c_j]["delta_basal_pct"] = 0
            eval_ejes[c_j]["delta_pct"] = 0
            eval_ejes[c_j]["razonamiento"] = msg_crit
            deltas_calculados[n_eje] = 0.0
        elif c_j in eval_ejes and isinstance(eval_ejes[c_j], dict):
            val_obj = eval_ejes[c_j]
            polaridad = str(val_obj.get("polaridad", "NEUTRO")).upper()
            magnitud = min(60, abs(_safe_int_pct(val_obj.get("delta_pct", 0), 0)))
            basal_mag = min(60, abs(_safe_int_pct(val_obj.get("delta_basal_pct", magnitud), magnitud)))

            if polaridad == "REGRESION" and (magnitud > 0 or basal_mag > 0):
                basal_efectivo = min(40, max(basal_mag, magnitud))
                magnitud = min(40, magnitud)
                if "ROJO" in sem_up:
                    # Red defensiva ROJO: protección somática total (0.0 dB), preservando basal para insignia 🛡️
                    pct_crec = 0
                    eval_ejes[c_j]["delta_basal_pct"] = basal_efectivo
                elif "AMARILLO" in sem_up:
                    # Red defensiva AMARILLO: atenúa a la mitad si el SLM no aplicó atenuación
                    if magnitud >= basal_efectivo:
                        magnitud = max(0, basal_efectivo // 2)
                    pct_crec = -magnitud
                    eval_ejes[c_j]["delta_basal_pct"] = basal_efectivo
                else:
                    if forzado_a_verde and basal_mag > 0:
                        magnitud = min(40, basal_mag)
                    pct_crec = -magnitud
                    eval_ejes[c_j]["delta_basal_pct"] = magnitud
            elif polaridad == "CRECIMIENTO" and magnitud > 0:
                if "AMARILLO" in sem_up or "ROJO" in sem_up:
                    max_amp_pct = 12 if "ROJO" in sem_up else 6
                    max_amp_db = 1.0 if "ROJO" in sem_up else 0.5
                    if basal_mag == 0:
                        basal_mag = magnitud
                    magnitud = min(60, magnitud, basal_mag + max_amp_pct)
                    db_basal_chk = calcular_delta_db(basal_mag)
                    db_final_chk = calcular_delta_db(magnitud)
                    if db_final_chk > round(db_basal_chk + max_amp_db, 1):
                        db_lim = round(db_basal_chk + max_amp_db, 1)
                        magnitud = max(basal_mag, int(round((10.0 ** (db_lim / 20.0) - 1.0) * 100.0)))
                    eval_ejes[c_j]["delta_basal_pct"] = basal_mag
                else:
                    if forzado_a_verde and basal_mag > 0:
                        magnitud = min(60, basal_mag)
                    eval_ejes[c_j]["delta_basal_pct"] = magnitud
                pct_crec = magnitud
            else:
                pct_crec = 0
                if not ("AMARILLO" in sem_up or "ROJO" in sem_up):
                    eval_ejes[c_j]["delta_basal_pct"] = 0

            eval_ejes[c_j]["delta_pct"] = pct_crec
            deltas_calculados[n_eje] = calcular_delta_db(pct_crec, semaforo=sem_up)
        else:
            deltas_calculados[n_eje] = 0.0

    return deltas_calculados


def obtener_tag_sociofisiologico(d_val, semaforo, basal_pct=None, final_pct=None):
    sem = str(semaforo).upper()
    if "VERDE" in sem or "N/A" in sem or "CRITICO" in sem:
        return ""
    emoji = "🔴" if "ROJO" in sem else ("🟡" if "AMARILLO" in sem else "")
    if not emoji or basal_pct is None or final_pct is None:
        return ""
    try:
        b_abs = abs(int(basal_pct))
        f_int = int(final_pct)
    except (ValueError, TypeError):
        return ""
    if b_abs == abs(f_int):
        return ""
    lang = st.session_state.lang
    if f_int > 0 and f_int > b_abs:
        db_basal = calcular_delta_db(b_abs)
        return (
            f" ⚡ *[Amplificado desde {fmt_db(db_basal)} dB (+{b_abs}%) · {emoji}]*"
            if lang == "es"
            else f" ⚡ *[Amplified from {fmt_db(db_basal)} dB (+{b_abs}%) · {emoji}]*"
        )
    if (d_val < 0 or f_int == 0) and b_abs > abs(f_int):
        db_basal = calcular_delta_db(-b_abs)
        return (
            f" 🛡️ *[Atenuado desde {fmt_db(db_basal)} dB (-{b_abs}%) · {emoji}]*"
            if lang == "es"
            else f" 🛡️ *[Dampened from {fmt_db(db_basal)} dB (-{b_abs}%) · {emoji}]*"
        )
    return ""


def parsear_json_ollama(raw_text):
    """Extrae y carga de forma tolerante un objeto JSON devuelto por Ollama."""
    clean_text = re.sub(r"^```(?:json)?\s*", "", raw_text, flags=re.MULTILINE)
    clean_text = re.sub(r"\s*```$", "", clean_text, flags=re.MULTILINE).strip()
    match_json = re.search(r"(\{[\s\S]*\})", clean_text)
    json_str = match_json.group(1) if match_json else clean_text
    try:
        return json.loads(json_str)
    except Exception:
        json_str_fixed = re.sub(r"(?<!\\)\n", " ", json_str)
        try:
            return json.loads(json_str_fixed)
        except Exception:
            return None


def compactar_expediente_para_reporte(nombre, nivel, materia, grupo, valores_db, historial):
    """Compactación determinista en Python para proteger la ventana de contexto en 4B y 9B."""
    conteo_sem = {"VERDE": 0, "AMARILLO": 0, "ROJO": 0, "ROJO_CRITICO": 0}
    evidencias_por_eje = {eje: [] for eje in EJE_NOMBRES}
    notas_docentes = []
    notas_educabilidad = []

    for idx, obs in enumerate(historial, 1):
        tipo = obs.get("tipo", "IA")
        tit_h = str(obs.get("titulo_hito", "") or "").strip()
        pref_h = f"Hito #{idx} ({tit_h})" if tit_h else f"Hito #{idx}"
        if obs.get("nota"):
            notas_docentes.append(f"{pref_h}: {obs['nota'][:240]}")
        elif tipo == "MANUAL" and obs.get("justificacion"):
            notas_docentes.append(f"{pref_h} [Manual]: {obs['justificacion'][:240]}")

        res_ia = obs.get("resultado_ia", {})
        est_edu = res_ia.get("estado_educabilidad", {})
        sem = str(est_edu.get("semaforo", "")).upper()
        if "CRITICO" in sem:
            conteo_sem["ROJO_CRITICO"] += 1
        elif "ROJO" in sem:
            conteo_sem["ROJO"] += 1
        elif "AMARILLO" in sem:
            conteo_sem["AMARILLO"] += 1
        elif "VERDE" in sem:
            conteo_sem["VERDE"] += 1
        if any(k in sem for k in ("AMARILLO", "ROJO")):
            ana = est_edu.get("analisis_previo_educabilidad", "")
            adv = est_edu.get("advertencia_pedagogica", "")
            detalle_edu = " ".join(x for x in (ana, adv) if x).strip()
            if detalle_edu:
                notas_educabilidad.append(f"Hito #{idx} [{sem}]: {detalle_edu[:260]}")

        eval_ejes = res_ia.get("evaluacion_ejes", {})
        deltas_h = obs.get("deltas", {})
        for c_j, n_eje in MAPEO_EJES.items():
            d_val = deltas_h.get(n_eje, 0.0)
            if abs(d_val) > 0.01:
                razon = eval_ejes.get(c_j, {}).get("razonamiento", obs.get("justificacion", ""))
                if razon:
                    evidencias_por_eje[n_eje].append(f"({fmt_db(d_val)} dB) {razon}")

    lineas_vec = []
    for eje in EJE_NOMBRES:
        val_db = float(valores_db.get(eje, 0.0))
        factor = 10.0 ** (val_db / 20.0)
        destacados = " | ".join(evidencias_por_eje[eje][-3:]) if evidencias_por_eje[eje] else "Sin evidencia directa registrada."
        lineas_vec.append(f"- {eje} [{EJES_DISPLAY['en'][eje]}]: {fmt_db(val_db)} dB ({fmt_factor(val_db)}) -> {destacados}")

    resumen = (
        f"Estudiante: {nombre}\n"
        f"Nivel educativo: {nivel}\n"
        f"Asignatura: {materia or 'General'} | Grupo: {grupo or 'N/A'}\n"
        f"Total de hitos acumulados: {len(historial)}\n"
        f"Historial de semáforos de educabilidad: Verde={conteo_sem['VERDE']}, Amarillo={conteo_sem['AMARILLO']}, Rojo={conteo_sem['ROJO']}, AlertaCrítica={conteo_sem['ROJO_CRITICO']}\n\n"
        f"PERFIL VECTORIAL ACUMULADO EN R8 Y EVIDENCIAS:\n"
        + "\n".join(lineas_vec)
        + (
            "\n\nCONTEXTO SOCIOFISIOLÓGICO / EDUCABILIDAD REGISTRADO (vulnerabilidad física/doméstica, NO es conducta sancionable):\n"
            + "\n".join(notas_educabilidad[-4:])
            if notas_educabilidad else ""
        )
        + "\n\nSÍNTESIS DE OBSERVACIONES RECIENTES:\n"
        + "\n".join(notas_docentes[-6:])
    )
    return resumen


def agregar_texto_formateado_docx(parrafo, texto):
    """Convierte **negritas** y *cursivas* en runs nativos de Word sin dejar asteriscos."""
    partes = re.split(r"(\*\*[^*]+?\*\*|\*[^*]+?\*)", texto)
    for parte in partes:
        if parte.startswith("**") and parte.endswith("**") and len(parte) > 4:
            run = parrafo.add_run(parte[2:-2])
            run.bold = True
        elif parte.startswith("*") and parte.endswith("*") and len(parte) > 2:
            run = parrafo.add_run(parte[1:-1])
            run.italic = True
        else:
            parrafo.add_run(parte)


def generar_docx_reporte(nombre, matricula, grupo, nivel, materia, marco_nombre, periodo, texto_reporte, valores_db, lang):
    """Genera un archivo Word (.docx) limpio en memoria con pie de página sobrio de Aula Viva®."""
    doc = Document()

    for sec in doc.sections:
        sec.top_margin = Inches(0.85)
        sec.bottom_margin = Inches(0.85)
        sec.left_margin = Inches(0.9)
        sec.right_margin = Inches(0.9)

        footer = sec.footer
        fp = footer.paragraphs[0]
        fp.alignment = WD_ALIGN_PARAGRAPH.CENTER
        frun = fp.add_run(TEXTS[lang]["docx_footer"])
        frun.font.size = Pt(8.5)
        frun.font.color.rgb = RGBColor(100, 116, 139)

    # Encabezado
    h1 = doc.add_heading(TEXTS[lang]["docx_doc_title"], level=1)
    h1.alignment = WD_ALIGN_PARAGRAPH.LEFT
    sub = doc.add_paragraph()
    sub_run = sub.add_run(f"{marco_nombre}" + (f"  |  {periodo}" if periodo else ""))
    sub_run.bold = True
    sub_run.font.size = Pt(11)
    sub_run.font.color.rgb = RGBColor(51, 65, 85)

    # Tabla de metadatos del estudiante
    nivel_docx = "—" if (not nivel or nivel == NIVELES_CANON[0] or str(nivel).startswith("--")) else NIVELES_DISPLAY[lang].get(nivel, nivel)
    meta_rows = (
        [
            ("Estudiante", nombre or "—", "Matrícula / ID", matricula or "—"),
            ("Nivel educativo", nivel_docx, "Grupo", grupo or "—"),
            ("Asignatura", materia or "—", "Fecha", datetime.now().strftime("%Y-%m-%d")),
        ]
        if lang == "es"
        else [
            ("Student", nombre or "—", "Student ID", matricula or "—"),
            ("Educational level", nivel_docx, "Group", grupo or "—"),
            ("Subject", materia or "—", "Date", datetime.now().strftime("%Y-%m-%d")),
        ]
    )
    tbl = doc.add_table(rows=len(meta_rows), cols=4)
    tbl.style = "Light Grid Accent 1"
    for r_i, (k1, v1, k2, v2) in enumerate(meta_rows):
        row = tbl.rows[r_i].cells
        row[0].text = k1
        row[1].text = str(v1)
        row[2].text = k2
        row[3].text = str(v2)
        for c_i in (0, 2):
            for p in row[c_i].paragraphs:
                for run in p.runs:
                    run.bold = True

    doc.add_paragraph("")

    # Cuerpo del reporte (interpretando encabezados, viñetas y tablas nativas Markdown)
    lineas_md = texto_reporte.splitlines()
    i_ln = 0
    while i_ln < len(lineas_md):
        s = lineas_md[i_ln].strip()
        if not s:
            i_ln += 1
            continue

        # Detectar tabla Markdown (| col | col | seguida de |---|---|)
        if "|" in s and i_ln + 1 < len(lineas_md):
            next_s = lineas_md[i_ln + 1].strip()
            if re.match(r"^\|?[\s:-]+\|[\s|:-]+\|?$", next_s):
                def _parse_md_row(row_str):
                    cleaned = row_str.strip()
                    if cleaned.startswith("|"):
                        cleaned = cleaned[1:]
                    if cleaned.endswith("|"):
                        cleaned = cleaned[:-1]
                    return [c.strip() for c in cleaned.split("|")]

                headers = _parse_md_row(s)
                rows_md = []
                j_ln = i_ln + 2
                while j_ln < len(lineas_md):
                    cand = lineas_md[j_ln].strip()
                    if not cand or "|" not in cand:
                        break
                    rows_md.append(_parse_md_row(cand))
                    j_ln += 1

                ncols = max(len(headers), max((len(r) for r in rows_md), default=0))
                if ncols > 0:
                    md_tbl = doc.add_table(rows=1 + len(rows_md), cols=ncols)
                    md_tbl.style = "Light Grid Accent 1"
                    hdr_cells = md_tbl.rows[0].cells
                    for ci in range(ncols):
                        hdr_cells[ci].text = ""
                        p_h = hdr_cells[ci].paragraphs[0]
                        agregar_texto_formateado_docx(p_h, headers[ci] if ci < len(headers) else "")
                        for run in p_h.runs:
                            run.bold = True
                    for ri, rdata in enumerate(rows_md, start=1):
                        rcells = md_tbl.rows[ri].cells
                        for ci in range(ncols):
                            rcells[ci].text = ""
                            p_c = rcells[ci].paragraphs[0]
                            agregar_texto_formateado_docx(p_c, rdata[ci] if ci < len(rdata) else "")
                    doc.add_paragraph("")
                i_ln = j_ln
                continue

        if s.startswith("### "):
            doc.add_heading(s[4:].replace("**", ""), level=3)
        elif s.startswith("## "):
            doc.add_heading(s[3:].replace("**", ""), level=2)
        elif s.startswith("# "):
            doc.add_heading(s[2:].replace("**", ""), level=2)
        elif s.startswith("- ") or s.startswith("* ") or s.startswith("• "):
            p = doc.add_paragraph(style="List Bullet")
            agregar_texto_formateado_docx(p, s[2:])
        else:
            p = doc.add_paragraph()
            agregar_texto_formateado_docx(p, s)
        i_ln += 1

    # Tabla de respaldo vectorial en R8
    doc.add_paragraph("")
    doc.add_heading(TEXTS[lang]["docx_vec_title"], level=2)
    vtbl = doc.add_table(rows=1, cols=3)
    vtbl.style = "Light List Accent 1"
    hdr = vtbl.rows[0].cells
    hdr[0].text = "Dimensión" if lang == "es" else "Dimension"
    hdr[1].text = "Acumulado (dB)" if lang == "es" else "Accumulated (dB)"
    hdr[2].text = "Factor (Weber-Fechner)"
    for c in hdr:
        for p in c.paragraphs:
            for run in p.runs:
                run.bold = True

    for eje in EJE_NOMBRES:
        val_db = float(valores_db.get(eje, 0.0))
        factor = 10.0 ** (val_db / 20.0)
        rc = vtbl.add_row().cells
        rc[0].text = EJES_DISPLAY[lang][eje]
        rc[1].text = f"{fmt_db(val_db)} dB"
        rc[2].text = fmt_factor(val_db)

    buf = io.BytesIO()
    doc.save(buf)
    buf.seek(0)
    return buf.getvalue()


def _pdf_safe_text(texto):
    if not texto:
        return ""
    reemplazos = {
        "ℝ⁸": "R8",
        "ℝ": "R",
        "⁸": "8",
        "™": "(TM)",
        "®": "(R)",
        "—": "-",
        "–": "-",
        "“": '"',
        "”": '"',
        "«": '"',
        "»": '"',
        "‘": "'",
        "’": "'",
        "•": "-",
        "…": "...",
        "≥": ">=",
        "≤": "<=",
        "⚡": "",
        "🛡️": "[Protegido]",
        "🛡": "[Protegido]",
        "🌌": "",
        "📄": "",
        "★": "*",
    }
    out = str(texto)
    for k, v in reemplazos.items():
        out = out.replace(k, v)
    return out.encode("latin-1", "replace").decode("latin-1")


def generar_pdf_reporte(nombre, matricula, grupo, nivel, materia, marco_nombre, periodo, texto_reporte, valores_db, lang):
    """Genera un PDF limpio en memoria con fpdf2 (encabezado, metadatos, cuerpo con tablas y resumen R8)."""
    pdf = FPDF(orientation="P", unit="mm", format="Letter")
    pdf.set_auto_page_break(auto=True, margin=16)
    pdf.set_margins(18, 16, 18)
    pdf.add_page()
    epw = pdf.epw

    # Título principal
    pdf.set_font("Helvetica", "B", 16)
    pdf.set_text_color(49, 46, 129)
    pdf.cell(epw, 9, _pdf_safe_text(f"PRISMA(TM) - {TEXTS[lang]['docx_doc_title']}"), new_x="LMARGIN", new_y="NEXT")

    pdf.set_font("Helvetica", "B", 10.5)
    pdf.set_text_color(51, 65, 85)
    sub_txt = f"{marco_nombre}" + (f"  |  {periodo}" if periodo else "")
    pdf.multi_cell(epw, 6, _pdf_safe_text(sub_txt), new_x="LMARGIN", new_y="NEXT")
    pdf.ln(2)

    nivel_pdf = "-" if (not nivel or nivel == NIVELES_CANON[0] or str(nivel).startswith("--")) else NIVELES_DISPLAY[lang].get(nivel, nivel)
    lbl_est = "Estudiante" if lang == "es" else "Student"
    lbl_id = "Matricula / ID" if lang == "es" else "Student ID"
    lbl_niv = "Nivel" if lang == "es" else "Level"
    lbl_grp = "Grupo" if lang == "es" else "Group"
    lbl_mat = "Asignatura" if lang == "es" else "Subject"
    lbl_fec = "Fecha" if lang == "es" else "Date"

    pdf.set_fill_color(241, 245, 249)
    pdf.set_draw_color(203, 213, 225)
    pdf.set_text_color(15, 23, 42)
    pdf.set_font("Helvetica", "", 9.5)
    meta_lines = [
        f"{lbl_est}: {nombre or '-'}   |   {lbl_id}: {matricula or '-'}   |   {lbl_grp}: {grupo or '-'}",
        f"{lbl_niv}: {nivel_pdf}   |   {lbl_mat}: {materia or '-'}   |   {lbl_fec}: {datetime.now().strftime('%Y-%m-%d')}",
    ]
    for ml in meta_lines:
        pdf.set_x(pdf.l_margin)
        pdf.multi_cell(epw, 6, _pdf_safe_text(ml), border=1, fill=True, new_x="LMARGIN", new_y="NEXT")
    pdf.ln(4)

    def _strip_md(txt):
        return re.sub(r"\*{1,2}([^*]+?)\*{1,2}", r"\1", txt)

    lineas_md = texto_reporte.splitlines()
    i_ln = 0
    while i_ln < len(lineas_md):
        s = lineas_md[i_ln].strip()
        if not s:
            pdf.ln(2)
            i_ln += 1
            continue

        if "|" in s and i_ln + 1 < len(lineas_md):
            next_s = lineas_md[i_ln + 1].strip()
            if re.match(r"^\|?[\s:-]+\|[\s|:-]+\|?$", next_s):
                def _parse_row_pdf(row_str):
                    cleaned = row_str.strip()
                    if cleaned.startswith("|"):
                        cleaned = cleaned[1:]
                    if cleaned.endswith("|"):
                        cleaned = cleaned[:-1]
                    return [_pdf_safe_text(_strip_md(c.strip())) for c in cleaned.split("|")]

                headers = _parse_row_pdf(s)
                rows_md = []
                j_ln = i_ln + 2
                while j_ln < len(lineas_md):
                    cand = lineas_md[j_ln].strip()
                    if not cand or "|" not in cand:
                        break
                    rows_md.append(_parse_row_pdf(cand))
                    j_ln += 1

                ncols = max(len(headers), max((len(r) for r in rows_md), default=0))
                if ncols > 0:
                    pdf.set_font("Helvetica", "", 9)
                    pdf.set_text_color(15, 23, 42)
                    try:
                        with pdf.table(borders_layout="ALL", line_height=5.5, padding=2) as tbl_pdf:
                            r0 = tbl_pdf.row()
                            for ci in range(ncols):
                                r0.cell(headers[ci] if ci < len(headers) else "")
                            for rdata in rows_md:
                                rr = tbl_pdf.row()
                                for ci in range(ncols):
                                    rr.cell(rdata[ci] if ci < len(rdata) else "")
                    except Exception:
                        for rdata in [headers] + rows_md:
                            pdf.set_x(pdf.l_margin)
                            pdf.multi_cell(epw, 5.5, " | ".join(rdata), new_x="LMARGIN", new_y="NEXT")
                    pdf.ln(3)
                i_ln = j_ln
                continue

        pdf.set_x(pdf.l_margin)
        if s.startswith("### "):
            pdf.set_font("Helvetica", "B", 11)
            pdf.set_text_color(30, 41, 59)
            pdf.multi_cell(epw, 6.5, _pdf_safe_text(_strip_md(s[4:])), new_x="LMARGIN", new_y="NEXT")
        elif s.startswith("## ") or s.startswith("# "):
            hdr_t = s[3:] if s.startswith("## ") else s[2:]
            pdf.ln(2)
            pdf.set_font("Helvetica", "B", 12)
            pdf.set_text_color(49, 46, 129)
            pdf.multi_cell(epw, 7, _pdf_safe_text(_strip_md(hdr_t)), new_x="LMARGIN", new_y="NEXT")
        elif s.startswith("- ") or s.startswith("* ") or s.startswith("• "):
            pdf.set_font("Helvetica", "", 10)
            pdf.set_text_color(15, 23, 42)
            pdf.multi_cell(epw, 5.8, _pdf_safe_text("  - " + _strip_md(s[2:])), new_x="LMARGIN", new_y="NEXT")
        else:
            pdf.set_font("Helvetica", "", 10)
            pdf.set_text_color(15, 23, 42)
            pdf.multi_cell(epw, 5.8, _pdf_safe_text(_strip_md(s)), new_x="LMARGIN", new_y="NEXT")
        i_ln += 1

    # Tabla vectorial R8
    pdf.ln(4)
    pdf.set_x(pdf.l_margin)
    pdf.set_font("Helvetica", "B", 11.5)
    pdf.set_text_color(49, 46, 129)
    pdf.multi_cell(epw, 7, _pdf_safe_text(TEXTS[lang]["docx_vec_title"]), new_x="LMARGIN", new_y="NEXT")
    pdf.ln(1)
    pdf.set_font("Helvetica", "", 9.2)
    pdf.set_text_color(15, 23, 42)
    try:
        with pdf.table(col_widths=(105, 38, 37), borders_layout="ALL", line_height=5.5, padding=2) as vtbl_pdf:
            rh = vtbl_pdf.row()
            rh.cell("Dimension" if lang == "en" else "Dimension")
            rh.cell("Accumulated (dB)" if lang == "en" else "Acumulado (dB)")
            rh.cell("Weber-Fechner")
            for eje in EJE_NOMBRES:
                val_db = float(valores_db.get(eje, 0.0))
                rr = vtbl_pdf.row()
                rr.cell(_pdf_safe_text(EJES_DISPLAY[lang][eje]))
                rr.cell(f"{fmt_db(val_db)} dB")
                rr.cell(fmt_factor(val_db))
    except Exception:
        for eje in EJE_NOMBRES:
            val_db = float(valores_db.get(eje, 0.0))
            pdf.set_x(pdf.l_margin)
            pdf.multi_cell(epw, 5.5, _pdf_safe_text(f"- {EJES_DISPLAY[lang][eje]}: {fmt_db(val_db)} dB ({fmt_factor(val_db)})"), new_x="LMARGIN", new_y="NEXT")

    pdf.ln(5)
    pdf.set_x(pdf.l_margin)
    pdf.set_font("Helvetica", "I", 8)
    pdf.set_text_color(100, 116, 139)
    pdf.multi_cell(epw, 5, _pdf_safe_text(TEXTS[lang]["docx_footer"]), align="C", new_x="LMARGIN", new_y="NEXT")

    out = pdf.output()
    return bytes(out) if isinstance(out, (bytes, bytearray)) else out.encode("latin-1")


# --- FAVICON VECTORIAL Y ESCUDO ANTI-RECARGA ---
components.html(
    """
    <script>
    (function() {
      const doc = window.parent.document;
      const svgIcon = "data:image/svg+xml," +
        "<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 100 100'>" +
        "<rect x='2' y='2' width='96' height='96' rx='20' fill='%23ffffff' stroke='%23d0d7de' stroke-width='4'/>" +
        "<polygon points='50,18 82,78 18,78' fill='none' stroke='%230969da' stroke-width='6'/>" +
        "<line x1='10' y1='56' x2='42' y2='48' stroke='%231f2328' stroke-width='4.5'/>" +
        "<line x1='58' y1='46' x2='90' y2='36' stroke='%239333ea' stroke-width='4'/>" +
        "<line x1='61' y1='52' x2='90' y2='52' stroke='%2316a34a' stroke-width='4'/>" +
        "<line x1='64' y1='58' x2='90' y2='68' stroke='%23d97706' stroke-width='4'/>" +
        "</svg>";
      doc.querySelectorAll("link[rel*='icon']").forEach(el => el.remove());
      const link = doc.createElement("link");
      link.rel = "icon";
      link.type = "image/svg+xml";
      link.href = svgIcon;
      doc.head.appendChild(link);
    })();
    </script>
    """,
    height=0,
    width=0
)

if len(st.session_state.get("historial_observaciones", [])) > 0:
    components.html(
        """
        <script>
        const mainWindow = window.parent.document.defaultView;
        if (!mainWindow._prismaGuardAttached) {
            mainWindow.addEventListener('beforeunload', function (e) {
                e.preventDefault();
                e.returnValue = '';
            });
            mainWindow._prismaGuardAttached = true;
        }
        </script>
        """,
        height=0,
        width=0
    )

# --- ESTILOS CSS ADAPTABLES (MODO CLARO Y MODO OSCURO) ---
st.markdown("""
<style>
    .block-container {
        padding-top: 3.2rem !important;
        padding-bottom: 1.5rem !important;
    }
    h1 {
        margin-top: 0rem !important;
        padding-top: 0rem !important;
    }
    [data-testid="stColumn"]:has(.sticky-radar-container) {
        position: -webkit-sticky !important;
        position: sticky !important;
        top: 3.8rem !important;
        align-self: flex-start !important;
        z-index: 99;
    }
    section[data-testid="stSidebar"][aria-expanded="false"] {
        width: 0 !important;
        min-width: 0 !important;
        max-width: 0 !important;
        overflow: hidden !important;
        visibility: hidden !important;
        pointer-events: none !important;
        border: none !important;
        padding: 0 !important;
    }
    section[data-testid="stSidebar"][aria-expanded="false"] > div {
        display: none !important;
    }
    .sticky-radar-container {
        max-height: calc(100vh - 2rem) !important;
        overflow-y: auto !important;
        padding-right: 0.4rem;
    }
    .stButton button {
        border-radius: 8px;
    }
    .staging-card {
        background-color: rgba(99, 102, 241, 0.08);
        border: 1.5px solid rgba(99, 102, 241, 0.65);
        border-radius: 10px;
        padding: 1rem;
        margin-bottom: 1rem;
    }
    .manual-staging-card {
        background-color: rgba(168, 85, 247, 0.08);
        border: 1.5px solid rgba(168, 85, 247, 0.65);
        border-radius: 10px;
        padding: 1rem;
        margin-bottom: 1rem;
    }
    .report-card {
        background-color: rgba(16, 185, 129, 0.07);
        border: 1.5px solid rgba(16, 185, 129, 0.55);
        border-radius: 10px;
        padding: 1rem;
        margin-top: 0.75rem;
        margin-bottom: 1rem;
    }
    .stAppDeployButton, [data-testid="stAppDeployButton"] {
        display: none !important;
    }
    .prisma-header-wrap {
        width: 100%;
        text-align: center;
        margin-bottom: 0.9rem;
    }
    .prisma-main-title {
        font-size: 2.35rem !important;
        font-weight: 700 !important;
        margin: 0 0 0.25rem 0 !important;
        padding: 0 !important;
        line-height: 1.18 !important;
        display: inline-flex;
        align-items: center;
        justify-content: center;
    }
    .prisma-footer-brand-row {
        display: inline-flex;
        align-items: center;
        justify-content: center;
        gap: 0.36rem;
        margin: 0 auto;
    }
    .prisma-main-sub {
        font-size: 1.28rem;
        font-weight: 600;
        margin: 0 0 0.35rem 0;
        line-height: 1.32;
        opacity: 0.92;
    }
    .prisma-main-cap {
        font-size: 0.86rem;
        opacity: 0.68;
        margin: 0 auto 0.45rem auto;
        max-width: 820px;
        line-height: 1.4;
    }
    .prisma-hero-quote-wrap {
        width: 100%;
        text-align: center;
        margin: 0.15rem 0 0 0;
    }
    .prisma-hero-quote {
        margin: 0;
        font-size: 0.96rem;
        font-style: italic;
        font-weight: 500;
        line-height: 1.45;
        background: linear-gradient(
            90deg,
            #6366F1 0%,
            #9333EA 22%,
            #2563EB 42%,
            #0891B2 58%,
            #16A34A 74%,
            #D97706 88%,
            #DC2626 100%
        );
        -webkit-background-clip: text;
        -webkit-text-fill-color: transparent;
        background-clip: text;
        display: inline-block;
    }
    .js-plotly-plot .plotly .modebar,
    .js-plotly-plot .plotly .modebar-group {
        background: transparent !important;
        background-color: transparent !important;
        opacity: 0.90 !important;
        visibility: visible !important;
    }
    [data-testid="stColumn"]:has(.sticky-radar-container) [data-testid="stElementToolbar"],
    [data-testid="stColumn"]:has(.sticky-radar-container) .stElementToolbar {
        opacity: 0.85 !important;
        visibility: visible !important;
        background: transparent !important;
        background-color: transparent !important;
        border: none !important;
        box-shadow: none !important;
    }
    [data-testid="stColumn"]:has(.sticky-radar-container) [data-testid="stElementToolbar"]:hover,
    [data-testid="stColumn"]:has(.sticky-radar-container) .stElementToolbar:hover {
        opacity: 1 !important;
    }
    [data-testid="stColumn"]:has(.sticky-radar-container) [data-testid="stElementToolbar"] button,
    [data-testid="stColumn"]:has(.sticky-radar-container) [data-testid="stElementToolbarButton"] {
        background: transparent !important;
        background-color: transparent !important;
    }
    .prisma-beta-banner {
        width: 100%;
        box-sizing: border-box;
        background: rgba(59, 130, 246, 0.12);
        border: 1px solid rgba(59, 130, 246, 0.28);
        border-radius: 0.5rem;
        padding: 0.75rem 1rem;
        margin: 0 auto 1rem auto;
        text-align: center !important;
        font-size: 0.92rem;
        line-height: 1.45;
    }
    .prisma-beta-banner a {
        font-weight: 600;
    }
    .prisma-footer {
        width: 100%;
        display: flex;
        flex-direction: column;
        align-items: center;
        margin-top: 2.2rem;
        padding-top: 1.0rem;
        border-top: 1px solid rgba(148, 163, 184, 0.28);
        font-size: 0.76rem;
        line-height: 1.5;
        text-align: center !important;
    }
    .prisma-footer-scope {
        width: 100%;
        max-width: 780px;
        margin: 0 auto 0.55rem auto !important;
        opacity: 0.72;
        text-align: center !important;
    }
    .prisma-footer-brand {
        margin: 0 auto !important;
        text-align: center !important;
        font-weight: 600;
        letter-spacing: 0.015em;
        background: linear-gradient(
            90deg,
            #6366F1 0%,
            #9333EA 22%,
            #2563EB 42%,
            #0891B2 58%,
            #16A34A 74%,
            #D97706 88%,
            #DC2626 100%
        );
        -webkit-background-clip: text;
        -webkit-text-fill-color: transparent;
        background-clip: text;
        display: inline-block;
    }
    .prisma-field-lbl {
        font-size: 0.875rem;
        margin-bottom: 0.22rem;
        line-height: 1.35;
    }
</style>
""", unsafe_allow_html=True)


# --- INICIALIZACIÓN DE ESTADO DE SESIÓN ---
def inicializar_estado():
    defaults = {
        "valores_db": {eje: 0.0 for eje in EJE_NOMBRES},
        "historial_observaciones": [],
        "analisis_pendiente": None,
        "meta_analisis_pendiente": None,
        "reporte_curricular_generado": None,
        "reporte_version": 0,
        "previsualizacion_manual": None,
        "procesando": False,
        "estudiantes_db": {},
        "mostrar_modal_resguardo": False,
        "mostrar_modal_confirmar_reiniciar": False,
        "json_ya_descargado": False,
        "input_nombre": "",
        "input_nivel": NIVELES_CANON[0],
        "input_nivel_custom": "",
        "input_materia": "",
        "input_hito_titulo": "",
        "input_hito_titulo_manual": "",
        "aula_browse_mode": "student",
        "input_matricula": "",
        "input_grupo": "",
        "input_nota": "",
        "input_justificacion": "",
        "input_descanso": OPCIONES_SUENO_CANON[0],
        "input_alimentacion": OPCIONES_ALIM_CANON[0],
        "input_bienestar": OPCIONES_BIEN_CANON[0],
        "input_marco": MARCO_PLACEHOLDER,
        "input_marco_custom_name": "",
        "custom_marcos": _cfg_inicial.get("custom_marcos", []),
        "input_periodo": "",
        "input_marco_custom": "",
        "modo_vis_key": "all",
    }
    for k, v in defaults.items():
        if k not in st.session_state:
            st.session_state[k] = v

    for eje in EJE_NOMBRES:
        if f"slider_{eje}" not in st.session_state:
            st.session_state[f"slider_{eje}"] = 0.0
        if f"num_{eje}" not in st.session_state:
            st.session_state[f"num_{eje}"] = 0.0


inicializar_estado()

# --- BANDERAS DIFERIDAS (SE EJECUTAN ANTES DE INSTANCIAR WIDGETS) ---
if st.session_state.get("flag_reset_todo", False):
    st.session_state.valores_db = {eje: 0.0 for eje in EJE_NOMBRES}
    st.session_state.historial_observaciones = []
    st.session_state.analisis_pendiente = None
    st.session_state.meta_analisis_pendiente = None
    st.session_state.reporte_curricular_generado = None
    st.session_state.previsualizacion_manual = None
    st.session_state.procesando = False
    st.session_state.input_nombre = ""
    st.session_state.input_matricula = ""
    st.session_state.input_grupo = ""
    st.session_state.input_nivel = NIVELES_CANON[0]
    st.session_state.input_nivel_custom = ""
    st.session_state.input_materia = ""
    st.session_state.input_nota = ""
    st.session_state.input_hito_titulo = ""
    st.session_state.input_hito_titulo_manual = ""
    st.session_state.input_justificacion = ""
    st.session_state.input_descanso = OPCIONES_SUENO_CANON[0]
    st.session_state.input_alimentacion = OPCIONES_ALIM_CANON[0]
    st.session_state.input_bienestar = OPCIONES_BIEN_CANON[0]
    st.session_state.json_ya_descargado = False
    st.session_state.mostrar_modal_resguardo = False
    st.session_state.mostrar_modal_confirmar_reiniciar = False
    st.session_state["debug_raw_ollama"] = ""
    for eje in EJE_NOMBRES:
        st.session_state[f"slider_{eje}"] = 0.0
        st.session_state[f"num_{eje}"] = 0.0
    st.session_state.flag_reset_todo = False

if st.session_state.get("flag_cargar_expediente") is not None:
    datos_c = st.session_state.flag_cargar_expediente
    st.session_state.flag_cargar_expediente = None
    vec_cargado = datos_c.get("vector_actual_db", {})
    st.session_state.valores_db = {eje: float(vec_cargado.get(eje, 0.0)) for eje in EJE_NOMBRES}
    st.session_state.historial_observaciones = datos_c.get("historial_observaciones", [])
    st.session_state.input_nombre = datos_c.get("estudiante", "")
    st.session_state.input_matricula = datos_c.get("matricula", "")
    st.session_state.input_grupo = datos_c.get("grupo", "")
    niv_c = str(datos_c.get("nivel_educativo", "") or "").strip()
    if niv_c in NIVELES_CANON and niv_c != NIVEL_CUSTOM_KEY:
        st.session_state.input_nivel = niv_c
        st.session_state.input_nivel_custom = ""
    elif niv_c and not niv_c.startswith("--"):
        st.session_state.input_nivel = NIVEL_CUSTOM_KEY
        st.session_state.input_nivel_custom = niv_c
    else:
        st.session_state.input_nivel = NIVELES_CANON[0]
        st.session_state.input_nivel_custom = ""
    st.session_state.input_materia = datos_c.get("materia", "")
    st.session_state.analisis_pendiente = None
    st.session_state.meta_analisis_pendiente = None
    st.session_state.reporte_curricular_generado = None
    st.session_state.previsualizacion_manual = None
    st.session_state["debug_raw_ollama"] = ""
    st.session_state.json_ya_descargado = True

if st.session_state.get("flag_limpiar_nota", False):
    st.session_state.input_nota = ""
    st.session_state.flag_limpiar_nota = False

if st.session_state.get("flag_limpiar_justificacion", False):
    st.session_state.input_justificacion = ""
    st.session_state.flag_limpiar_justificacion = False

if st.session_state.get("flag_reset_calib", False):
    for eje in EJE_NOMBRES:
        st.session_state[f"slider_{eje}"] = 0.0
        st.session_state[f"num_{eje}"] = 0.0
    st.session_state.flag_reset_calib = False

if st.session_state.get("flag_limpiar_hito_titulo", False):
    st.session_state.input_hito_titulo = ""
    st.session_state.flag_limpiar_hito_titulo = False

if st.session_state.get("flag_limpiar_hito_titulo_manual", False):
    st.session_state.input_hito_titulo_manual = ""
    st.session_state.flag_limpiar_hito_titulo_manual = False

if st.session_state.get("flag_set_marco") is not None:
    st.session_state.input_marco = st.session_state.flag_set_marco
    st.session_state.flag_set_marco = None

if st.session_state.get("flag_clear_custom_marco_inputs", False):
    st.session_state.input_marco_custom_name = ""
    st.session_state.input_marco_custom = ""
    st.session_state.flag_clear_custom_marco_inputs = False

if st.session_state.get("flag_cargar_ficha_blanca") is not None:
    ficha_b = st.session_state.flag_cargar_ficha_blanca
    st.session_state.flag_cargar_ficha_blanca = None
    st.session_state.valores_db = {eje: 0.0 for eje in EJE_NOMBRES}
    st.session_state.historial_observaciones = []
    st.session_state.analisis_pendiente = None
    st.session_state.meta_analisis_pendiente = None
    st.session_state.reporte_curricular_generado = None
    st.session_state.previsualizacion_manual = None
    st.session_state["debug_raw_ollama"] = ""
    st.session_state.input_nombre = ficha_b.get("estudiante", "")
    st.session_state.input_matricula = ficha_b.get("matricula", "")
    st.session_state.input_grupo = ficha_b.get("grupo", "")
    niv_b = str(ficha_b.get("nivel_educativo", "") or "").strip()
    if niv_b in NIVELES_CANON and niv_b != NIVEL_CUSTOM_KEY:
        st.session_state.input_nivel = niv_b
        st.session_state.input_nivel_custom = ""
    elif niv_b and not niv_b.startswith("--"):
        st.session_state.input_nivel = NIVEL_CUSTOM_KEY
        st.session_state.input_nivel_custom = niv_b
    else:
        st.session_state.input_nivel = NIVELES_CANON[0]
        st.session_state.input_nivel_custom = ""
    st.session_state.input_materia = ficha_b.get("materia", "")
    st.session_state.input_nota = ""
    st.session_state.input_hito_titulo = ""
    st.session_state.input_hito_titulo_manual = ""
    st.session_state.input_justificacion = ""
    st.session_state.json_ya_descargado = False
    for eje in EJE_NOMBRES:
        st.session_state[f"slider_{eje}"] = 0.0
        st.session_state[f"num_{eje}"] = 0.0


# --- ESTADO DE BLOQUEO GLOBAL (PROCESANDO O ALARMA CRÍTICA ACTIVA) ---
alerta_critica_activa = False
if st.session_state.analisis_pendiente:
    alerta_critica_activa = any(
        "ROJO_CRITICO" in str(item.get("resultado_ia", {}).get("estado_educabilidad", {}).get("semaforo", "")).upper()
        for item in st.session_state.analisis_pendiente.get("hitos", [])
    )
bloqueo_ui = st.session_state.procesando or alerta_critica_activa

if alerta_critica_activa:
    st.markdown(
        "<style>"
        "[data-testid='stColumn']:has(.sticky-radar-container) {"
        "  opacity: 0.30 !important;"
        "  pointer-events: none !important;"
        "  filter: grayscale(0.55);"
        "}"
        "</style>",
        unsafe_allow_html=True
    )


def obtener_deltas_ia_pendientes():
    deltas_tot = {eje: 0.0 for eje in EJE_NOMBRES}
    if st.session_state.analisis_pendiente and not alerta_critica_activa:
        for item in st.session_state.analisis_pendiente.get("hitos", []):
            for eje, d_v in item.get("deltas", {}).items():
                deltas_tot[eje] = round(deltas_tot[eje] + float(d_v), 1)
    return deltas_tot


# --- CALLBACKS SEGUROS ---
def sync_slider_a_num(eje_nombre):
    st.session_state[f"num_{eje_nombre}"] = float(st.session_state[f"slider_{eje_nombre}"])


def sync_num_a_slider(eje_nombre):
    st.session_state[f"slider_{eje_nombre}"] = float(st.session_state[f"num_{eje_nombre}"])


def on_change_matricula():
    mat_val = st.session_state.input_matricula
    if mat_val in st.session_state.estudiantes_db:
        reg = st.session_state.estudiantes_db[mat_val]
        st.session_state.input_nombre = reg.get("nombre", "")
        st.session_state.input_grupo = reg.get("grupo", "")
        niv = reg.get("nivel", NIVELES_CANON[0])
        st.session_state.input_nivel = niv if niv in NIVELES_CANON else NIVELES_CANON[0]
        st.session_state.input_materia = reg.get("materia", "")


def marcar_descargado():
    st.session_state.json_ya_descargado = True


# --- PERSISTENCIA DE EXPEDIENTE EN DISCO ---
def construir_expediente_payload(nombre, matricula, grupo, nivel="", materia="", ciclo_id="2026", es_cierre=False):
    """Construye el nombre y el payload JSON del expediente en memoria sin escribir a disco."""
    fecha_iso = datetime.now().strftime("%y%m%d")
    hora_iso = datetime.now().strftime("%H%M%S")
    nom_clean = limpiar_cadena(nombre)
    grp_clean = limpiar_cadena(grupo)
    ciclo_clean = limpiar_cadena(ciclo_id)

    n_h = len(st.session_state.historial_observaciones)
    hito_str = f"_Hito{n_h:02d}" if n_h > 0 else ""

    mat_slug = f"_{limpiar_cadena(materia)}" if str(materia or "").strip() else ""
    sufijo = f"_CIERRE_{ciclo_clean}.json" if es_cierre else f"{hito_str}_PRISMA.json"
    filename = f"{fecha_iso}_{hora_iso}_{nom_clean}_{grp_clean}{mat_slug}{sufijo}"

    exp_data = {
        "tipo_archivo": "CIERRE_CICLO" if es_cierre else "EXPEDIENTE_ACTIVO",
        "ciclo_escolar": ciclo_id,
        "estudiante": nombre,
        "matricula": matricula,
        "grupo": grupo,
        "nivel_educativo": nivel,
        "materia": materia,
        "ultimo_registro_educabilidad": {
            "sueno": st.session_state.get("input_descanso", OPCIONES_SUENO_CANON[0]),
            "alimentacion": st.session_state.get("input_alimentacion", OPCIONES_ALIM_CANON[0]),
            "bienestar": st.session_state.get("input_bienestar", OPCIONES_BIEN_CANON[0]),
        },
        "ultima_actualizacion": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "vector_actual_db": dict(st.session_state.valores_db),
        "historial_observaciones": list(st.session_state.historial_observaciones)
    }
    return filename, exp_data


def guardar_expediente_disco(nombre, matricula, grupo, nivel="", materia="", ciclo_id="2026", es_cierre=False):
    filename, exp_data = construir_expediente_payload(
        nombre, matricula, grupo, nivel, materia, ciclo_id=ciclo_id, es_cierre=es_cierre
    )
    filepath = os.path.join(DIR_EXPEDIENTES, filename)
    with open(filepath, "w", encoding="utf-8") as f:
        json.dump(exp_data, f, indent=2, ensure_ascii=False)
    registrar_perfil_estudiante(nombre, matricula, grupo, nivel)
    return filename, exp_data


# --- DIÁLOGOS DE CONTROL (MODALES) ---
@st.dialog("💾 PRISMA™")
def modal_exportar_resguardo(nombre, matricula, grupo, nivel, materia):
    st.session_state.mostrar_modal_resguardo = False
    nombre_mostrar = nombre if nombre else ("Estudiante" if st.session_state.lang == "es" else "Student")
    st.markdown(f"### {t('modal_save_title')}")
    st.write(t("modal_save_body").format(name=nombre_mostrar))
    st.caption(t("modal_save_cap"))

    filename_export, exp_data = construir_expediente_payload(nombre, matricula, grupo, nivel, materia)

    col_m1, col_m2 = st.columns([0.6, 0.4])
    with col_m1:
        st.download_button(
            label=t("modal_save_dl"),
            data=json.dumps(exp_data, indent=2, ensure_ascii=False),
            file_name=filename_export,
            mime="application/json",
            type="primary",
            **_STRETCH,
            on_click=marcar_descargado
        )
    with col_m2:
        if st.button(t("modal_save_cont"), **_STRETCH):
            st.rerun()


@st.dialog("⚠️ PRISMA™")
def modal_confirmar_reiniciar():
    st.markdown(f"### {t('modal_reset_title')}")
    st.write(t("modal_reset_body"))
    st.write(t("modal_reset_ask"))

    filename_export, exp_data = construir_expediente_payload(
        st.session_state.input_nombre,
        st.session_state.input_matricula,
        st.session_state.input_grupo,
        (st.session_state.input_nivel_custom.strip() if st.session_state.input_nivel == NIVEL_CUSTOM_KEY else st.session_state.input_nivel),
        st.session_state.input_materia
    )

    if st.download_button(
        label=t("modal_reset_dl"),
        data=json.dumps(exp_data, indent=2, ensure_ascii=False),
        file_name=filename_export,
        mime="application/json",
        type="primary",
        **_STRETCH
    ):
        st.session_state.flag_reset_todo = True
        st.rerun()

    st.markdown("---")
    col_r1, col_r2 = st.columns([0.55, 0.45])
    with col_r1:
        if st.button(t("modal_reset_force"), type="secondary", **_STRETCH):
            st.session_state.flag_reset_todo = True
            st.rerun()
    with col_r2:
        if st.button(t("modal_cancel"), **_STRETCH):
            st.session_state.mostrar_modal_confirmar_reiniciar = False
            st.rerun()


# --- ENCABEZADO PRINCIPAL (PUBLIC BETA) ---
_beta_msg = (
    "🧪 <strong>Public Beta:</strong> PRISMA™ está en fase final de calibración comunitaria previa al lanzamiento institucional v1.0 · <strong>aulaviva.lat</strong>"
    if st.session_state.lang == "es"
    else "🧪 <strong>Public Beta:</strong> PRISMA™ is in final community calibration ahead of the institutional v1.0 release · <strong>aulaviva.lat</strong>"
)
st.markdown(f"<div class='prisma-beta-banner'>{_beta_msg}</div>", unsafe_allow_html=True)
_sub_clean = t("app_subtitle").lstrip("# ").strip()
st.markdown(
    f"<div class='prisma-header-wrap'>"
    f"<h1 class='prisma-main-title'>{KHEPER_HEADER_SVG}<span>{t('app_title')}</span></h1>"
    f"<div class='prisma-main-sub'>{_sub_clean}</div>"
    f"<div class='prisma-main-cap'>{t('app_caption')}</div>"
    f"<div class='prisma-hero-quote-wrap'><span class='prisma-hero-quote'>{t('app_quote')}</span></div>"
    f"</div>",
    unsafe_allow_html=True
)


# --- SIDEBAR: IDIOMA, MOTOR, EXPEDIENTES Y ADMIN ---
with st.sidebar:
    st.header(t("sidebar_header"))

    if "lang_selector_ui" not in st.session_state:
        st.session_state.lang_selector_ui = st.session_state.lang

    def on_change_lang_ui():
        st.session_state.lang = st.session_state.lang_selector_ui
        guardar_config_local(lang=st.session_state.lang)

    st.radio(
        "🌐 Language / Idioma",
        options=["es", "en"],
        format_func=lambda x: "Español" if x == "es" else "English",
        horizontal=True,
        key="lang_selector_ui",
        on_change=on_change_lang_ui,
        disabled=st.session_state.procesando
    )

    st.markdown("---")
    st.markdown(f"<h3 style='margin:0 0 0.4rem 0;font-size:1.15rem;'>{PRISMA_SVG_ICON}{t('engine_header')}</h3>", unsafe_allow_html=True)
    if not OLLAMA_ONLINE:
        st.warning(t("engine_offline"))
    else:
        opciones_motor = ["prisma-engine-4b", "prisma-engine-9b"]
        for m_ext in MOTORES_INSTALADOS:
            if m_ext not in opciones_motor:
                opciones_motor.append(m_ext)

        if "selector_motor_ui" not in st.session_state or st.session_state.selector_motor_ui not in opciones_motor:
            st.session_state.selector_motor_ui = st.session_state.modelo_activo if st.session_state.modelo_activo in opciones_motor else opciones_motor[0]

        def fmt_motor_opcion(m_key):
            instalado = m_key in MOTORES_INSTALADOS
            estado = t("engine_ready") if instalado else t("engine_missing")
            if m_key in PRISMA_ENGINE_CATALOG:
                meta = PRISMA_ENGINE_CATALOG[m_key]
                ram_lbl = meta["ram_es"] if st.session_state.lang == "es" else meta["ram_en"]
                return f"{meta['short']} ({ram_lbl}) · {estado}"
            return f"{m_key} · {estado}"

        def on_change_motor_ui():
            sel = st.session_state.selector_motor_ui
            if sel in MOTORES_INSTALADOS:
                st.session_state.modelo_activo = sel
                guardar_config_local(modelo_activo=sel)

        motor_ui_sel = st.selectbox(
            t("engine_select"),
            options=opciones_motor,
            format_func=fmt_motor_opcion,
            key="selector_motor_ui",
            on_change=on_change_motor_ui,
            disabled=bloqueo_ui
        )

        if not MOTORES_INSTALADOS:
            st.warning(t("engine_none"))

        if motor_ui_sel not in MOTORES_INSTALADOS and motor_ui_sel in PRISMA_ENGINE_CATALOG:
            meta_sel = PRISMA_ENGINE_CATALOG[motor_ui_sel]
            ram_actual = detectar_ram_gb_local()
            st.info(t("engine_install_prompt").format(ram=ram_actual))
            if ram_actual < meta_sel["min_ram"]:
                st.warning(t("engine_ram_warn").format(ram=ram_actual))
            if st.button(
                t("engine_install_btn").format(name=meta_sel["short"], size=meta_sel["size"]),
                type="primary",
                **_STRETCH,
                disabled=bloqueo_ui
            ):
                pbar = st.progress(0.0)
                sbox = st.empty()
                try:
                    instalar_motor_desde_app(motor_ui_sel, pbar, sbox, lang=st.session_state.lang)
                    st.session_state.modelo_activo = motor_ui_sel
                    guardar_config_local(modelo_activo=motor_ui_sel)
                    sbox.success(t("engine_install_ok").format(name=meta_sel["short"]))
                    st.rerun()
                except Exception as exc:
                    sbox.error(f"{t('engine_install_err')} {exc}")

    with st.expander(t("lang_matrix_title"), expanded=False):
        st.markdown(t("lang_matrix_body"))

    st.checkbox(
        "🧪 Responder en el idioma de la nota (Experimental)"
        if st.session_state.lang == "es"
        else "🧪 Respond in the note's language (Experimental)",
        key="exp_note_lang",
        value=False,
        disabled=bloqueo_ui,
        help=(
            "Solo Español e Inglés están calibrados y auditados por Aula Viva®."
            if st.session_state.lang == "es"
            else "Only English and Spanish are calibrated and audited by Aula Viva®."
        )
    )
    if st.session_state.get("exp_note_lang", False):
        st.caption(
            "⚠️ Modo experimental: únicamente Español e Inglés están calibrados y auditados por Aula Viva®."
            if st.session_state.lang == "es"
            else "⚠️ Experimental mode: only English and Spanish are calibrated and audited by Aula Viva®."
        )

    st.markdown("---")
    st.subheader(t("wf_header"))
    if st.button(t("btn_reset"), **_STRETCH, type="primary", disabled=bloqueo_ui):
        if len(st.session_state.historial_observaciones) > 0 and not st.session_state.get("json_ya_descargado", False):
            st.session_state.mostrar_modal_confirmar_reiniciar = True
            st.rerun()
        else:
            st.session_state.flag_reset_todo = True
            st.rerun()

    if len(st.session_state.historial_observaciones) > 0 and st.session_state.input_nombre.strip():
        fn_sb, data_sb = construir_expediente_payload(
            st.session_state.input_nombre,
            st.session_state.input_matricula,
            st.session_state.input_grupo,
            (st.session_state.input_nivel_custom.strip() if st.session_state.input_nivel == NIVEL_CUSTOM_KEY else st.session_state.input_nivel),
            st.session_state.input_materia
        )
        st.download_button(
            label=t("export_sidebar_btn"),
            data=json.dumps(data_sb, indent=2, ensure_ascii=False),
            file_name=fn_sb,
            mime="application/json",
            **_STRETCH,
            on_click=marcar_descargado,
            disabled=bloqueo_ui
        )

    st.markdown("---")
    st.subheader(t("aula_header"))
    _perfiles_aula, _recs_aula = escanear_aula_local()
    if not _perfiles_aula and not _recs_aula:
        st.caption(t("aula_empty"))
    else:
        _modo_aula = st.radio(
            "AulaMode",
            options=["student", "subject"],
            format_func=lambda m: t("aula_by_student") if m == "student" else t("aula_by_subject"),
            horizontal=True,
            key="aula_browse_mode",
            disabled=bloqueo_ui,
            label_visibility="collapsed"
        )
        if _modo_aula == "student":
            _stu_keys = sorted(_perfiles_aula.keys(), key=lambda k: _perfiles_aula[k]["estudiante"].lower())
            _stu_sel = st.selectbox(
                t("aula_pick_student"),
                options=["__NONE__"] + _stu_keys,
                format_func=lambda k: (
                    ("-- Selecciona estudiante --" if st.session_state.lang == "es" else "-- Select student --")
                    if k == "__NONE__"
                    else f"{_perfiles_aula[k]['estudiante']}" + (f" ({_perfiles_aula[k]['grupo']})" if _perfiles_aula[k].get('grupo') else "")
                ),
                key="aula_stu_sel",
                disabled=bloqueo_ui
            )
            if _stu_sel != "__NONE__":
                _pf = _perfiles_aula[_stu_sel]
                _recs_stu = sorted(
                    [r for r in _recs_aula if r["student_key"] == _stu_sel],
                    key=lambda r: r["ultima_actualizacion"],
                    reverse=True
                )
                if st.button(t("aula_btn_blank"), key="btn_aula_blank_stu", disabled=bloqueo_ui, **_STRETCH):
                    st.session_state.flag_cargar_ficha_blanca = {
                        "estudiante": _pf["estudiante"],
                        "matricula": _pf.get("matricula", ""),
                        "grupo": _pf.get("grupo", ""),
                        "nivel_educativo": _pf.get("nivel_educativo", ""),
                        "materia": "",
                    }
                    st.rerun()
                if _recs_stu:
                    _rec_idx = st.selectbox(
                        t("aula_pick_rec"),
                        options=list(range(len(_recs_stu))),
                        format_func=lambda i: f"{etiqueta_materia(_recs_stu[i]['materia'], st.session_state.lang)} · {_recs_stu[i]['n_hitos']} {'hitos' if st.session_state.lang == 'es' else 'obs'} ({_recs_stu[i]['ultima_actualizacion'][:10]})",
                        key="aula_rec_stu_sel",
                        disabled=bloqueo_ui
                    )
                    if st.button(t("aula_btn_open"), key="btn_aula_open_stu", type="primary", disabled=bloqueo_ui, **_STRETCH):
                        try:
                            with open(_recs_stu[_rec_idx]["filepath"], "r", encoding="utf-8") as _rf:
                                st.session_state.flag_cargar_expediente = json.load(_rf)
                            st.rerun()
                        except Exception as _e_open:
                            st.error(f"{t('load_err')} {_e_open}")
        else:
            _subjs_map = {}
            for _r in _recs_aula:
                _mk = _r["subject_key"]
                if _mk not in _subjs_map:
                    _subjs_map[_mk] = etiqueta_materia(_r["materia"], st.session_state.lang)
            _subj_keys = sorted(_subjs_map.keys(), key=lambda k: _subjs_map[k].lower())
            if not _subj_keys:
                st.caption(t("aula_empty"))
            else:
                _subj_sel = st.selectbox(
                    t("aula_pick_subject"),
                    options=["__NONE__"] + _subj_keys,
                    format_func=lambda k: (
                        ("-- Selecciona materia --" if st.session_state.lang == "es" else "-- Select subject --")
                        if k == "__NONE__"
                        else _subjs_map[k]
                    ),
                    key="aula_subj_sel",
                    disabled=bloqueo_ui
                )
                if _subj_sel != "__NONE__":
                    _recs_mat = sorted(
                        [r for r in _recs_aula if r["subject_key"] == _subj_sel],
                        key=lambda r: r["estudiante"].lower()
                    )
                    _rm_idx = st.selectbox(
                        t("aula_pick_rec"),
                        options=list(range(len(_recs_mat))),
                        format_func=lambda i: f"{_recs_mat[i]['estudiante']}" + (f" ({_recs_mat[i]['grupo']})" if _recs_mat[i].get('grupo') else "") + f" · {_recs_mat[i]['n_hitos']} {'hitos' if st.session_state.lang == 'es' else 'obs'}",
                        key="aula_rec_mat_sel",
                        disabled=bloqueo_ui
                    )
                    if st.button(t("aula_btn_open"), key="btn_aula_open_mat", type="primary", disabled=bloqueo_ui, **_STRETCH):
                        try:
                            with open(_recs_mat[_rm_idx]["filepath"], "r", encoding="utf-8") as _rf:
                                st.session_state.flag_cargar_expediente = json.load(_rf)
                            st.rerun()
                        except Exception as _e_open:
                            st.error(f"{t('load_err')} {_e_open}")

    st.markdown("---")
    st.subheader(t("load_header_ext"))
    archivo_cargado = st.file_uploader(
        t("load_uploader"),
        type=["json"],
        disabled=bloqueo_ui,
        help=t("load_help")
    )

    btn_importar = st.button(t("btn_load"), disabled=(archivo_cargado is None or bloqueo_ui), **_STRETCH)
    if btn_importar and archivo_cargado is not None:
        try:
            datos = json.load(archivo_cargado)
            if datos.get("matricula"):
                niv_tmp = datos.get("nivel_educativo", NIVELES_CANON[0])
                st.session_state.estudiantes_db[datos["matricula"]] = {
                    "nombre": datos.get("estudiante", ""),
                    "grupo": datos.get("grupo", ""),
                    "nivel": niv_tmp if niv_tmp in NIVELES_CANON else NIVELES_CANON[0],
                    "materia": datos.get("materia", "")
                }
            st.session_state.flag_cargar_expediente = datos
            st.success(t("load_ok"))
            st.rerun()
        except Exception as e:
            st.error(f"{t('load_err')} {e}")

    es_admin = False
    st.markdown("---")
    st.header("🏫 Edición Institucional" if st.session_state.lang == "es" else "🏫 Institutional Edition")
    st.caption(
        "Funciones de gestión escolar disponibles bajo licencia anual para centros educativos:"
        if st.session_state.lang == "es"
        else "School-wide management capabilities available under an annual institutional license:"
    )
    if st.session_state.lang == "es":
        st.markdown(
            "- 🔒 **Generación de reportes oficiales por lote** (grupo o cohorte completo en `.docx`, listos para validación docente)\n"
            "- 🔒 **Cierre oficial de ciclo (Tabula Rasa)** con archivo histórico inmutable\n"
            "- 🔒 **Trayectoria histórica multi-ciclo** en el espejo ℝ⁸\n"
            "- 🔒 **Consolidación por grupo y despliegue escolar 100 % sin internet**"
        )
        st.info("¿Te interesa para tu escuela? Escribe a **prisma@aulaviva.lat** o visita **aulaviva.lat**")
    else:
        st.markdown(
            "- 🔒 **Batch official report generation** (full group or cohort `.docx` exports, ready for educator validation)\n"
            "- 🔒 **Official end-of-cycle archive (Tabula Rasa)** with immutable records\n"
            "- 🔒 **Multi-cycle historical trajectory** in the ℝ⁸ mirror\n"
            "- 🔒 **Group consolidation & air-gapped school-wide deployment**"
        )
        st.info("Interested for your school? Contact **prisma@aulaviva.lat** or visit **aulaviva.lat**")


# --- SECCIÓN 1: FICHA DEL ESTUDIANTE ---
st.subheader(t("sec1_title"))
col_f1, col_f2, col_f3 = st.columns([0.38, 0.37, 0.25])

with col_f1:
    st.markdown(f"<div class='prisma-field-lbl'>{t('lbl_name')}</div>", unsafe_allow_html=True)
    nom_in = st.text_input("f_name", key="input_nombre", placeholder="María López", disabled=bloqueo_ui, label_visibility="collapsed")
with col_f2:
    st.markdown(f"<div class='prisma-field-lbl'>{t('lbl_id')}</div>", unsafe_allow_html=True)
    mat_in = st.text_input("f_id", key="input_matricula", placeholder="A012345", on_change=on_change_matricula, disabled=bloqueo_ui, label_visibility="collapsed")
with col_f3:
    st.markdown(f"<div class='prisma-field-lbl'>{t('lbl_group')}</div>", unsafe_allow_html=True)
    grp_in = st.text_input("f_group", key="input_grupo", placeholder="2B", disabled=bloqueo_ui, label_visibility="collapsed")

col_ctx1, col_ctx2 = st.columns([0.6, 0.4])
with col_ctx1:
    st.markdown(f"<div class='prisma-field-lbl'>{t('lbl_level')}</div>", unsafe_allow_html=True)
    nivel_in = st.selectbox(
        "f_level",
        options=NIVELES_CANON,
        format_func=lambda n: NIVELES_DISPLAY[st.session_state.lang].get(n, n),
        key="input_nivel",
        disabled=bloqueo_ui,
        label_visibility="collapsed"
    )
with col_ctx2:
    st.markdown(f"<div class='prisma-field-lbl'>{t('lbl_subject')}</div>", unsafe_allow_html=True)
    materia_in = st.text_input("f_subject", key="input_materia", placeholder="STEM / Lab", disabled=bloqueo_ui, label_visibility="collapsed")

nivel_custom_in = ""
if nivel_in == NIVEL_CUSTOM_KEY:
    st.markdown(f"<div class='prisma-field-lbl'>{t('lbl_level_custom')}</div>", unsafe_allow_html=True)
    nivel_custom_in = st.text_input(
        "f_level_custom",
        key="input_nivel_custom",
        placeholder=t("ph_level_custom"),
        disabled=bloqueo_ui,
        label_visibility="collapsed"
    )

nivel_efectivo = nivel_custom_in.strip() if nivel_in == NIVEL_CUSTOM_KEY else nivel_in

if mat_in and nom_in:
    st.session_state.estudiantes_db[mat_in] = {
        "nombre": nom_in,
        "grupo": grp_in,
        "nivel": nivel_efectivo,
        "materia": materia_in
    }

# --- SECCIÓN 2: ESTADO DE EDUCABILIDAD ---
st.markdown("---")
st.subheader(t("sec2_title"))
st.caption(t("sec2_caption"))

col_e1, col_e2, col_e3 = st.columns(3)
with col_e1:
    st.markdown(f"<div class='prisma-field-lbl'>{t('lbl_sleep')}</div>", unsafe_allow_html=True)
    st.selectbox(
        "f_sleep",
        options=OPCIONES_SUENO_CANON,
        format_func=lambda x: OPCIONES_SUENO_DISPLAY[st.session_state.lang][x],
        key="input_descanso",
        disabled=bloqueo_ui,
        label_visibility="collapsed"
    )
with col_e2:
    st.markdown(f"<div class='prisma-field-lbl'>{t('lbl_food')}</div>", unsafe_allow_html=True)
    st.selectbox(
        "f_food",
        options=OPCIONES_ALIM_CANON,
        format_func=lambda x: OPCIONES_ALIM_DISPLAY[st.session_state.lang][x],
        key="input_alimentacion",
        disabled=bloqueo_ui,
        label_visibility="collapsed"
    )
with col_e3:
    st.markdown(f"<div class='prisma-field-lbl'>{t('lbl_well')}</div>", unsafe_allow_html=True)
    st.selectbox(
        "f_well",
        options=OPCIONES_BIEN_CANON,
        format_func=lambda x: OPCIONES_BIEN_DISPLAY[st.session_state.lang][x],
        key="input_bienestar",
        disabled=bloqueo_ui,
        label_visibility="collapsed"
    )

st.markdown("---")

# --- COLUMNAS PRINCIPALES (IZQUIERDA: OPERACIÓN | DERECHA: RADAR STICKY) ---
col_izq, col_der = st.columns([0.46, 0.54])

with col_izq:
    # --- SECCIÓN 3: NOTA NARRATIVA ---
    st.subheader(t("sec3_title"))
    _lock_analizar = bloqueo_ui or (st.session_state.analisis_pendiente is not None)
    with st.form(key="form_nota_docente", clear_on_submit=False):
        st.markdown(f"<div class='prisma-field-lbl'>{t('lbl_hito_title')}</div>", unsafe_allow_html=True)
        st.text_input(
            "f_hito_title",
            key="input_hito_titulo",
            placeholder=t("ph_hito_title"),
            disabled=_lock_analizar,
            label_visibility="collapsed"
        )
        st.markdown(f"<div class='prisma-field-lbl'>{t('lbl_note')}</div>", unsafe_allow_html=True)
        nota_docente = st.text_area(
            "f_note",
            key="input_nota",
            height=130,
            disabled=_lock_analizar,
            label_visibility="collapsed"
        )
        st.caption(t("ph_note"))
        btn_analizar = st.form_submit_button(
            t("btn_analyze") if not st.session_state.procesando else t("btn_analyzing"),
            type="primary",
            disabled=_lock_analizar,
            **_STRETCH
        )
    if st.session_state.analisis_pendiente is not None and not alerta_critica_activa:
        st.caption(t("hint_pending_ia"))

    if btn_analizar and not st.session_state.procesando:
        if not nom_in.strip():
            st.error(t("err_no_name"))
        elif nivel_in == NIVELES_CANON[0]:
            st.error(t("err_no_level"))
        elif nivel_in == NIVEL_CUSTOM_KEY and not nivel_custom_in.strip():
            st.error(t("err_no_level_custom"))
        elif not nota_docente.strip():
            st.error(t("err_no_note"))
        else:
            st.session_state.procesando = True
            st.rerun()

    # Proceso activo de inferencia
    if st.session_state.procesando and st.session_state.input_nota.strip():
        texto_nota = st.session_state.input_nota.strip()
        modelo_actual = resolver_modelo_ollama(st.session_state.get("modelo_activo", "prisma-engine-4b"), st.session_state.lang)
        with st.spinner(t("spinner_note").format(model=modelo_actual)):
            hubo_falla = False
            try:
                sueno_val = st.session_state.get("input_descanso", OPCIONES_SUENO_CANON[0])
                nutri_val = st.session_state.get("input_alimentacion", OPCIONES_ALIM_CANON[0])
                bienestar_val = st.session_state.get("input_bienestar", OPCIONES_BIEN_CANON[0])
                es_todo_optimo = (
                    sueno_val == OPCIONES_SUENO_CANON[1]
                    and nutri_val == OPCIONES_ALIM_CANON[1]
                    and bienestar_val == OPCIONES_BIEN_CANON[1]
                )

                if st.session_state.lang == "en":
                    nivel_ctx = NIVELES_DISPLAY["en"].get(nivel_efectivo, nivel_efectivo)
                    bio_items = []
                    if sueno_val != OPCIONES_SUENO_CANON[0]:
                        bio_items.append(f"Sleep: [{OPCIONES_SUENO_DISPLAY['en'].get(sueno_val, sueno_val)}]")
                    if nutri_val != OPCIONES_ALIM_CANON[0]:
                        bio_items.append(f"Food/Nutrition: [{OPCIONES_ALIM_DISPLAY['en'].get(nutri_val, nutri_val)}]")
                    if bienestar_val != OPCIONES_BIEN_CANON[0]:
                        bio_items.append(f"Holistic well-being: [{OPCIONES_BIEN_DISPLAY['en'].get(bienestar_val, bienestar_val)}]")
                    opt_hint_en = " (Confirmed optimal baseline: semaforo MUST be VERDE unless narrative explicitly reports physical/somatic distress or critical life-safety risk)" if es_todo_optimo else ""
                    bio_line = f"- Biopsychosocial record: {' | '.join(bio_items)}{opt_hint_en}\n" if bio_items else ""
                    encabezado_contexto = (
                        f"FORMATIVE CONTEXT:\n"
                        f"- Student: {nom_in}\n"
                        f"- Educational Level: {nivel_ctx}\n"
                        f"- Subject / Space: {materia_in if materia_in else 'General'}\n"
                        f"{bio_line}"
                    )
                    user_prompt = f'{encabezado_contexto}\nNarrative observation: "{texto_nota}"'
                else:
                    bio_items = []
                    if sueno_val != OPCIONES_SUENO_CANON[0]:
                        bio_items.append(f"Sueño: [{sueno_val}]")
                    if nutri_val != OPCIONES_ALIM_CANON[0]:
                        bio_items.append(f"Nutrición: [{nutri_val}]")
                    if bienestar_val != OPCIONES_BIEN_CANON[0]:
                        bio_items.append(f"Bienestar integral: [{bienestar_val}]")
                    opt_hint_es = " (Condición basal óptima confirmada: semaforo DEBE ser VERDE salvo que la nota reporte malestar físico/somático explícito o riesgo vital)" if es_todo_optimo else ""
                    bio_line = f"- Registro sociofisiológico: {' | '.join(bio_items)}{opt_hint_es}\n" if bio_items else ""
                    encabezado_contexto = (
                        f"CONTEXTO FORMATIVO:\n"
                        f"- Estudiante: {nom_in}\n"
                        f"- Nivel Educativo: {nivel_efectivo}\n"
                        f"- Asignatura / Espacio: {materia_in if materia_in else 'General'}\n"
                        f"{bio_line}"
                    )
                    user_prompt = f'{encabezado_contexto}\nNota narrativa: "{texto_nota}"'

                if st.session_state.get("exp_note_lang", False):
                    user_prompt += (
                        "\n\n[EXPERIMENTAL LANGUAGE OVERRIDE]: Write all narrative text values "
                        "('razonamiento', 'analisis_previo_educabilidad', 'advertencia_pedagogica') "
                        "strictly in the SAME language as the teacher's narrative observation above, "
                        "while keeping all JSON keys and enum tokens (VERDE/AMARILLO/ROJO/ROJO_CRITICO/CRECIMIENTO/REGRESION/NEUTRO) exact."
                    )

                payload = {
                    "model": modelo_actual,
                    "prompt": user_prompt,
                    "format": "json",
                    "think": False,
                    "options": {
                        "temperature": 0.0,
                        "num_predict": 2048,
                        "num_ctx": 8192
                    },
                    "stream": False
                }

                response = post_ollama_generate(payload, timeout=180)
                if response.status_code == 200:
                    data_ollama = response.json()
                    raw_text = data_ollama.get("response", "").strip()
                    st.session_state["debug_raw_ollama"] = raw_text

                    res_json = parsear_json_ollama(raw_text)
                    eval_ejes = {}
                    if res_json and isinstance(res_json.get("evaluacion_ejes"), dict):
                        eval_ejes = res_json["evaluacion_ejes"]
                        est_educ = res_json.get("estado_educabilidad", {})
                        semaforo_ia = str(est_educ.get("semaforo", "VERDE")).upper()
                        adv_pedag = est_educ.get("advertencia_pedagogica", "")
                    else:
                        sem_match = re.search(r'"semaforo"\s*:\s*"([^"]+)"', raw_text, re.IGNORECASE)
                        semaforo_ia = sem_match.group(1).upper() if sem_match else "VERDE"
                        adv_match = re.search(r'"advertencia_pedagogica"\s*:\s*"([^"]+)"', raw_text, re.IGNORECASE)
                        adv_pedag = adv_match.group(1) if adv_match else ""
                        res_json = {
                            "estudiante": nom_in,
                            "estado_educabilidad": {
                                "semaforo": semaforo_ia,
                                "advertencia_pedagogica": adv_pedag
                            },
                            "evaluacion_ejes": {}
                        }
                        for c_j in MAPEO_EJES.keys():
                            m_pct = re.search(rf'"{c_j}"\s*:\s*\{{[^}}]*?"delta_pct"\s*:\s*([+-]?\d+)', raw_text)
                            m_pol = re.search(rf'"{c_j}"\s*:\s*\{{[^}}]*?"polaridad"\s*:\s*"([^"]+)"', raw_text)
                            m_raz = re.search(rf'"{c_j}"\s*:\s*\{{[^}}]*?"razonamiento"\s*:\s*"([^"\\]*(?:\\.[^"\\]*)*)"', raw_text)
                            eval_ejes[c_j] = {
                                "polaridad": m_pol.group(1).upper() if m_pol else "NEUTRO",
                                "delta_pct": int(m_pct.group(1)) if m_pct else 0,
                                "razonamiento": m_raz.group(1) if m_raz else ""
                            }
                        res_json["evaluacion_ejes"] = eval_ejes

                    alerta_local = detectar_alerta_critica_local(texto_nota)
                    es_critico = ("ROJO_CRITICO" in semaforo_ia) or alerta_local
                    if es_critico:
                        est_out = res_json.setdefault("estado_educabilidad", {})
                        est_out["semaforo"] = "ROJO_CRITICO"
                        if alerta_local and "ROJO_CRITICO" not in semaforo_ia:
                            est_out["analisis_previo_educabilidad"] = (
                                "Activación inmediata del freno por candado local de salvaguarda ante revelación explícita de riesgo."
                                if st.session_state.lang == "es"
                                else "Immediate halt triggered by deterministic safeguarding lock on explicit risk disclosure."
                            )
                            est_out["advertencia_pedagogica"] = (
                                "Buscar contención/acompañamiento profesional urgente."
                                if st.session_state.lang == "es"
                                else "Seek urgent human containment and professional safeguarding support immediately."
                            )
                        semaforo_ia = "ROJO_CRITICO"
                    else:
                        es_rojo_explicito = (
                            "< 5 horas" in sueno_val
                            or "Ayuno" in nutri_val
                            or "Malestar agudo" in bienestar_val
                        )
                        es_amarillo_explicito = (
                            "5 - 7 horas" in sueno_val
                            or "Parcial" in nutri_val
                            or "Malestar moderado" in bienestar_val
                        )
                        forzado_a_verde = False
                        if es_rojo_explicito and "ROJO" not in semaforo_ia:
                            semaforo_ia = "ROJO"
                            res_json.setdefault("estado_educabilidad", {})["semaforo"] = "ROJO"
                        elif es_amarillo_explicito and semaforo_ia == "VERDE":
                            semaforo_ia = "AMARILLO"
                            res_json.setdefault("estado_educabilidad", {})["semaforo"] = "AMARILLO"
                        elif not es_rojo_explicito and not es_amarillo_explicito and semaforo_ia != "VERDE":
                            if not detectar_senal_somatica_texto(texto_nota):
                                semaforo_ia = "VERDE"
                                forzado_a_verde = True
                                est_out = res_json.setdefault("estado_educabilidad", {})
                                est_out["semaforo"] = "VERDE"
                                est_out["analisis_previo_educabilidad"] = (
                                    "Condición basal estable; aplicar criterios estándar."
                                    if st.session_state.lang == "es"
                                    else "Stable baseline condition; apply standard criteria."
                                )
                                est_out["advertencia_pedagogica"] = (
                                    "Condición sociofisiológica basal estable."
                                    if st.session_state.lang == "es"
                                    else "Stable biopsychosocial baseline."
                                )

                    deltas_calculados = procesar_evaluacion_ejes(
                        eval_ejes,
                        semaforo_ia,
                        es_critico,
                        lang=st.session_state.lang,
                        forzado_a_verde=(False if es_critico else forzado_a_verde)
                    )

                    st.session_state.analisis_pendiente = {
                        "modo": "SIMPLE",
                        "hitos": [{
                            "sub_idx": 1,
                            "titulo_hito": st.session_state.get("input_hito_titulo", "").strip(),
                            "nota": texto_nota,
                            "registro_educabilidad": {
                                "sueno": sueno_val,
                                "alimentacion": nutri_val,
                                "bienestar": bienestar_val,
                            },
                            "modelo_usado": modelo_actual,
                            "idioma_ui": st.session_state.lang,
                            "deltas": deltas_calculados,
                            "resultado_ia": res_json
                        }]
                    }
                else:
                    st.error(f"⚠️ HTTP {response.status_code} (Ollama).")
                    hubo_falla = True
            except Exception as e:
                st.error(f"⚠️ Error Ollama: {e}")
                hubo_falla = True
            finally:
                st.session_state.procesando = False
                if not hubo_falla:
                    st.rerun()

    if st.session_state.get("debug_raw_ollama"):
        with st.expander(t("debug_raw"), expanded=False):
            st.code(st.session_state["debug_raw_ollama"], language="json")

    # --- STAGING / PREVISUALIZACIÓN DE IA ---
    if st.session_state.analisis_pendiente:
        with st.container(border=True):
            hitos_p = st.session_state.analisis_pendiente["hitos"]
            hay_rojo_critico = any(
                "ROJO_CRITICO" in str(item.get("resultado_ia", {}).get("estado_educabilidad", {}).get("semaforo", "")).upper()
                for item in hitos_p
            )

            if hay_rojo_critico:
                st.error(t("crit_title"))
                st.markdown(t("crit_body"))
                st.markdown(t("crit_action"))

                col_cr1, col_cr2 = st.columns([0.62, 0.38])
                with col_cr1:
                    if st.button(t("btn_crit_log"), type="primary", **_STRETCH, disabled=st.session_state.procesando):
                        for item in hitos_p:
                            st.session_state.historial_observaciones.append({
                                "tipo": "ALERTA_CRITICA",
                                "timestamp": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                                "titulo_hito": item.get("titulo_hito", ""),
                                "nota": item["nota"],
                                "registro_educabilidad": item.get("registro_educabilidad", {}),
                                "modelo_usado": item.get("modelo_usado", ""),
                                "idioma_ui": item.get("idioma_ui", st.session_state.lang),
                                "deltas": {eje: 0.0 for eje in EJE_NOMBRES},
                                "resultado_ia": item["resultado_ia"],
                                "vector_snapshot": dict(st.session_state.valores_db)
                            })
                        st.session_state.analisis_pendiente = None
                        st.session_state.previsualizacion_manual = None
                        st.session_state.json_ya_descargado = False
                        st.session_state.flag_limpiar_nota = True
                        st.session_state.flag_limpiar_hito_titulo = True
                        guardar_expediente_disco(nom_in, mat_in, grp_in, nivel_efectivo, materia_in)
                        st.session_state.mostrar_modal_resguardo = True
                        st.rerun()
                with col_cr2:
                    if st.button(t("btn_crit_discard"), disabled=st.session_state.procesando, **_STRETCH):
                        st.session_state.analisis_pendiente = None
                        st.session_state.previsualizacion_manual = None
                        st.session_state.flag_limpiar_nota = True
                        st.session_state.flag_limpiar_hito_titulo = True
                        st.rerun()
            else:
                st.markdown(t("staging_title"))
                st.caption(t("staging_caption"))

                for item in hitos_p:
                    res_ia = item.get("resultado_ia", {})
                    est_educ = res_ia.get("estado_educabilidad", {})
                    semaforo = str(est_educ.get("semaforo", "VERDE")).upper()
                    adv_pedag = est_educ.get("advertencia_pedagogica", "")

                    if "ROJO" in semaforo:
                        st.error(f"{t('sem_red')} {adv_pedag}")
                    elif "AMARILLO" in semaforo:
                        st.warning(f"{t('sem_yellow')} {adv_pedag}")
                    else:
                        st.success(f"{t('sem_green')} {adv_pedag or t('sem_green_default')}")

                    res_ejes = res_ia.get("evaluacion_ejes", {})
                    hubo_eje = False
                    for c_j, n_eje in MAPEO_EJES.items():
                        d_val = item["deltas"].get(n_eje, 0.0)
                        pct_val = res_ejes.get(c_j, {}).get("delta_pct", 0)
                        basal_val = res_ejes.get(c_j, {}).get("delta_basal_pct", abs(pct_val))
                        protegido_cero = (
                            abs(d_val) <= 0.01
                            and isinstance(pct_val, int) and pct_val == 0
                            and isinstance(basal_val, int) and basal_val > 0
                            and ("ROJO" in semaforo or "AMARILLO" in semaforo)
                        )
                        if abs(d_val) > 0.01 or protegido_cero:
                            hubo_eje = True
                            razon = res_ejes.get(c_j, {}).get("razonamiento", "")
                            pct_str = " (0%)" if protegido_cero else f" ({pct_val:+d}%)"
                            color_tag = (
                                f":blue[**0.0 dB**{pct_str}]" if protegido_cero
                                else f":green[**{fmt_db(d_val)} dB**{pct_str}]"
                            )
                            tag_socio = obtener_tag_sociofisiologico(d_val, semaforo, basal_pct=basal_val, final_pct=pct_val)
                            st.markdown(f"  └ **{eje_label(n_eje)}:** {color_tag}{tag_socio} — *{razon}*")
                    if not hubo_eje:
                        st.caption(t("hist_no_deltas"))

                st.markdown("---")
                col_s1, col_s2 = st.columns([0.55, 0.45])
                with col_s1:
                    if st.button(t("btn_accept"), type="primary", disabled=bloqueo_ui, **_STRETCH):
                        for item in hitos_p:
                            for eje, d_val in item["deltas"].items():
                                st.session_state.valores_db[eje] = round(st.session_state.valores_db[eje] + float(d_val), 1)
                            st.session_state.historial_observaciones.append({
                                "tipo": "IA",
                                "timestamp": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                                "titulo_hito": item.get("titulo_hito", ""),
                                "nota": item["nota"],
                                "registro_educabilidad": item.get("registro_educabilidad", {}),
                                "modelo_usado": item.get("modelo_usado", ""),
                                "idioma_ui": item.get("idioma_ui", st.session_state.lang),
                                "deltas": item["deltas"],
                                "resultado_ia": item["resultado_ia"],
                                "vector_snapshot": dict(st.session_state.valores_db)
                            })
                        st.session_state.analisis_pendiente = None
                        st.session_state.previsualizacion_manual = None
                        st.session_state.json_ya_descargado = False
                        st.session_state.flag_limpiar_nota = True
                        st.session_state.flag_limpiar_hito_titulo = True
                        guardar_expediente_disco(nom_in, mat_in, grp_in, nivel_efectivo, materia_in)
                        st.session_state.mostrar_modal_resguardo = True
                        st.rerun()

                with col_s2:
                    if st.button(t("btn_reject"), **_STRETCH, disabled=bloqueo_ui):
                        st.session_state.analisis_pendiente = None
                        st.session_state.previsualizacion_manual = None
                        st.rerun()

    # --- SECCIÓN 4: CALIBRACIÓN MANUAL DOCENTE (SUMADA EN VIVO SOBRE PRISMA) ---
    st.markdown("---")
    st.subheader(t("sec6_title"))
    st.caption(t("sec6_caption"))

    deltas_ia_pend = obtener_deltas_ia_pendientes()
    hay_ia_pendiente = (st.session_state.analisis_pendiente is not None and not alerta_critica_activa)

    for eje in EJE_NOMBRES:
        base_eje = round(st.session_state.valores_db[eje] + (deltas_ia_pend[eje] if hay_ia_pendiente else 0.0), 1)
        sufijo_ia = f" &nbsp;*(PRISMA: {fmt_db(deltas_ia_pend[eje])} dB)*" if (hay_ia_pendiente and abs(deltas_ia_pend[eje]) > 0.01) else ""
        st.markdown(f"**{eje_label(eje)}** &nbsp;·&nbsp; `{fmt_db(base_eje)} dB`{sufijo_ia}")
        col_c1, col_c2 = st.columns([0.7, 0.3])
        with col_c1:
            st.slider(
                f"Slider {eje}",
                min_value=-6.0,
                max_value=6.0,
                step=0.1,
                key=f"slider_{eje}",
                on_change=sync_slider_a_num,
                args=(eje,),
                disabled=bloqueo_ui,
                label_visibility="collapsed"
            )
        with col_c2:
            st.number_input(
                f"Val {eje}",
                min_value=-6.0,
                max_value=6.0,
                step=0.1,
                key=f"num_{eje}",
                on_change=sync_num_a_slider,
                args=(eje,),
                disabled=bloqueo_ui,
                label_visibility="collapsed"
            )

    st.markdown(f"<div class='prisma-field-lbl'>{t('lbl_hito_title_manual')}</div>", unsafe_allow_html=True)
    st.text_input(
        "f_hito_title_manual",
        key="input_hito_titulo_manual",
        placeholder=t("ph_hito_title"),
        disabled=bloqueo_ui,
        label_visibility="collapsed"
    )
    st.markdown(f"<div class='prisma-field-lbl'>{t('lbl_justif')}</div>", unsafe_allow_html=True)
    justificacion_docente = st.text_area(
        "f_justif",
        key="input_justificacion",
        height=80,
        disabled=bloqueo_ui,
        label_visibility="collapsed"
    )
    st.caption(t("ph_justif"))

    if st.button(t("btn_prev_manual"), type="secondary", disabled=bloqueo_ui, **_STRETCH):
        if not nom_in.strip():
            st.error(t("err_no_name"))
        elif nivel_in == NIVELES_CANON[0]:
            st.error(t("err_no_level"))
        elif nivel_in == NIVEL_CUSTOM_KEY and not nivel_custom_in.strip():
            st.error(t("err_no_level_custom"))
        elif justificacion_docente.strip():
            deltas_propuestos = {eje: float(st.session_state[f"num_{eje}"]) for eje in EJE_NOMBRES}
            if any(abs(v) > 0.001 for v in deltas_propuestos.values()):
                st.session_state.previsualizacion_manual = deltas_propuestos
                st.rerun()
            else:
                st.error(t("err_manual_zero"))
        else:
            st.error(t("err_manual_justif"))

    if st.session_state.previsualizacion_manual and not alerta_critica_activa:
        with st.container(border=True):
            st.markdown(t("manual_card_title"))
            st.caption(t("manual_card_caption"))

            for eje, d_v in st.session_state.previsualizacion_manual.items():
                if abs(d_v) > 0.001:
                    base_eje = round(st.session_state.valores_db[eje] + (deltas_ia_pend[eje] if hay_ia_pendiente else 0.0), 1)
                    val_nuevo = round(base_eje + d_v, 1)
                    st.write(f"• **{eje_label(eje)}:** `{fmt_db(base_eje)} dB` ➔ **`{fmt_db(val_nuevo)} dB`** (`{fmt_db(d_v)} dB`)")

            st.write(f'{t("manual_justif_lbl")} *"{st.session_state.input_justificacion}"*')
            st.markdown("---")
            col_m1, col_m2 = st.columns([0.62, 0.38])
            with col_m1:
                if st.button(t("btn_manual_confirm"), type="primary", **_STRETCH, disabled=bloqueo_ui):
                    # 1) Si hay análisis de PRISMA pendiente, registrarlo PRIMERO para conservar el orden causal (#N PRISMA -> #N+1 Manual)
                    if hay_ia_pendiente:
                        for item in st.session_state.analisis_pendiente["hitos"]:
                            for eje, d_ia in item["deltas"].items():
                                st.session_state.valores_db[eje] = round(st.session_state.valores_db[eje] + float(d_ia), 1)
                            st.session_state.historial_observaciones.append({
                                "tipo": "IA",
                                "timestamp": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                                "titulo_hito": item.get("titulo_hito", ""),
                                "nota": item["nota"],
                                "registro_educabilidad": item.get("registro_educabilidad", {}),
                                "modelo_usado": item.get("modelo_usado", ""),
                                "idioma_ui": item.get("idioma_ui", st.session_state.lang),
                                "deltas": item["deltas"],
                                "resultado_ia": item["resultado_ia"],
                                "vector_snapshot": dict(st.session_state.valores_db)
                            })
                        st.session_state.analisis_pendiente = None
                        st.session_state.flag_limpiar_nota = True
                        st.session_state.flag_limpiar_hito_titulo = True

                    # 2) Luego registrar el ajuste manual docente sobre ese estado
                    for eje in EJE_NOMBRES:
                        st.session_state.valores_db[eje] = round(st.session_state.valores_db[eje] + float(st.session_state.previsualizacion_manual[eje]), 1)
                    st.session_state.historial_observaciones.append({
                        "tipo": "MANUAL",
                        "timestamp": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                        "titulo_hito": st.session_state.get("input_hito_titulo_manual", "").strip(),
                        "justificacion": st.session_state.input_justificacion,
                        "deltas": st.session_state.previsualizacion_manual,
                        "vector_snapshot": dict(st.session_state.valores_db)
                    })
                    st.session_state.previsualizacion_manual = None
                    st.session_state.json_ya_descargado = False
                    st.session_state.flag_limpiar_justificacion = True
                    st.session_state.flag_limpiar_hito_titulo_manual = True
                    st.session_state.flag_reset_calib = True
                    guardar_expediente_disco(nom_in, mat_in, grp_in, nivel_efectivo, materia_in)
                    st.session_state.mostrar_modal_resguardo = True
                    st.rerun()
            with col_m2:
                if st.button(t("btn_manual_cancel"), **_STRETCH, disabled=bloqueo_ui):
                    st.session_state.previsualizacion_manual = None
                    st.rerun()

    # --- HISTORIAL DE HITOS ACUMULADOS ---
    if st.session_state.historial_observaciones:
        st.markdown("---")
        st.subheader(f"{t('hist_title')} ({len(st.session_state.historial_observaciones)})")

        for idx, obs in enumerate(reversed(st.session_state.historial_observaciones), 1):
            num_obs = len(st.session_state.historial_observaciones) - idx + 1
            tipo_hito = obs.get("tipo", "IA")

            if tipo_hito == "IA":
                etiqueta_tipo = t("tag_ia")
            elif tipo_hito == "MANUAL":
                etiqueta_tipo = t("tag_manual")
            elif tipo_hito == "META_ANALISIS":
                etiqueta_tipo = t("tag_meta")
            elif tipo_hito == "ALERTA_CRITICA":
                etiqueta_tipo = t("tag_crit")
            else:
                etiqueta_tipo = t("tag_tabula")

            ts = obs.get("timestamp", "")
            tit_h = str(obs.get("titulo_hito", "") or "").strip()
            tit_lbl = f" — {tit_h}" if tit_h else ""
            with st.expander(f"#{num_obs}{tit_lbl} — {ts} [{etiqueta_tipo}]", expanded=(num_obs == len(st.session_state.historial_observaciones))):
                if tipo_hito == "ALERTA_CRITICA":
                    st.error(t("crit_title"))
                    if obs.get("nota"):
                        st.write(f'{t("hist_note_lbl")} *"{obs["nota"]}"*')
                    st.caption(t("crit_action"))
                elif tipo_hito in ("IA", "META_ANALISIS"):
                    if obs.get("nota"):
                        st.write(f'{t("hist_note_lbl")} *"{obs["nota"]}"*')
                    elif obs.get("justificacion"):
                        st.write(f"*{obs['justificacion']}*")

                    res_ia_hist = obs.get("resultado_ia", {})
                    est_edu_hist = res_ia_hist.get("estado_educabilidad", obs.get("educabilidad", {}))
                    sem_hist = str(est_edu_hist.get("semaforo", "N/A")).upper()
                    adv_hist = est_edu_hist.get("advertencia_pedagogica", "")

                    if "ROJO" in sem_hist:
                        st.error(f"{t('sem_red')} {adv_hist}")
                    elif "AMARILLO" in sem_hist:
                        st.warning(f"{t('sem_yellow')} {adv_hist}")
                    elif "VERDE" in sem_hist:
                        st.success(f"{t('sem_green')} {adv_hist or t('sem_green_default')}")

                    st.markdown(t("hist_breakdown"))
                    deltas_hist = obs.get("deltas", {})
                    eval_ejes = res_ia_hist.get("evaluacion_ejes", {})
                    hubo_cambios = False
                    for c_j, n_eje in MAPEO_EJES.items():
                        delta = deltas_hist.get(n_eje, 0.0)
                        pct_eje = eval_ejes.get(c_j, {}).get("delta_pct", "") if isinstance(eval_ejes, dict) else ""
                        basal_eje = eval_ejes.get(c_j, {}).get("delta_basal_pct", abs(pct_eje) if isinstance(pct_eje, int) else 0) if isinstance(eval_ejes, dict) else 0
                        protegido_cero = (
                            abs(delta) <= 0.01
                            and isinstance(pct_eje, int) and pct_eje == 0
                            and isinstance(basal_eje, int) and basal_eje > 0
                            and ("ROJO" in sem_hist or "AMARILLO" in sem_hist)
                        )
                        if abs(delta) > 0.01 or protegido_cero:
                            hubo_cambios = True
                            razon = eval_ejes.get(c_j, {}).get("razonamiento", "") if isinstance(eval_ejes, dict) else ""
                            pct_str = " (0%)" if protegido_cero else (f" ({pct_eje:+d}%)" if isinstance(pct_eje, int) else "")
                            color_tag = (
                                f":blue[**0.0 dB**{pct_str}]" if protegido_cero
                                else f":green[**{fmt_db(delta)} dB**{pct_str}]"
                            )
                            tag_socio_hist = obtener_tag_sociofisiologico(delta, sem_hist, basal_pct=basal_eje, final_pct=pct_eje if isinstance(pct_eje, int) else None)
                            st.markdown(f"• **{eje_label(n_eje)}:** {color_tag}{tag_socio_hist} — *{razon}*")
                    if not hubo_cambios:
                        st.caption(t("hist_no_deltas"))
                elif tipo_hito == "MANUAL":
                    st.write(f'{t("hist_manual_lbl")} *"{obs.get("justificacion", "")}"*')
                    for eje_nom, delta_val in obs.get("deltas", {}).items():
                        if abs(delta_val) > 0.01:
                            st.caption(f"• **{eje_label(eje_nom)}:** `{fmt_db(delta_val)} dB` ({t('hist_direct_adj')})")
                else:
                    st.write(f'{t("hist_trans_lbl")} *"{obs.get("justificacion", "")}"*')

    # --- SECCIÓN 5: REPORTE OFICIAL + EXPORTACIÓN .DOCX / .PDF ---
    st.markdown("---")
    st.subheader(t("sec5_title"))
    st.caption(t("sec5_caption"))

    saved_marcos = st.session_state.get("custom_marcos", [])
    saved_map = {f"custom:{m['id']}": m for m in saved_marcos if isinstance(m, dict) and m.get("id")}
    marco_options = (
        [MARCO_PLACEHOLDER, "SEP_NEM", "IB", "CCH", "CAMBRIDGE", "HIGHER_ED", "GENERAL_PRISMA"]
        + list(saved_map.keys())
        + ["CUSTOM"]
    )
    if st.session_state.get("input_marco") not in marco_options:
        st.session_state.input_marco = MARCO_PLACEHOLDER

    def fmt_marco_opt(k):
        if k in saved_map:
            return f"★ {saved_map[k]['nombre']}"
        return MARCOS_CURRICULARES[k][st.session_state.lang]

    col_rep1, col_rep2 = st.columns([0.62, 0.38])
    with col_rep1:
        marco_sel = st.selectbox(
            t("lbl_framework"),
            options=marco_options,
            format_func=fmt_marco_opt,
            key="input_marco",
            disabled=bloqueo_ui
        )
    with col_rep2:
        periodo_in = st.text_input(
            t("lbl_period"),
            key="input_periodo",
            placeholder=t("ph_period"),
            disabled=bloqueo_ui
        )

    custom_criteria = ""
    if marco_sel in saved_map:
        m_obj = saved_map[marco_sel]
        custom_criteria = m_obj.get("criterios", "")
        with st.expander(f"★ {m_obj['nombre']}", expanded=False):
            st.caption(custom_criteria)
            if st.button("🗑️ Eliminar este marco" if st.session_state.lang == "es" else "🗑️ Delete framework", key=f"del_m_{m_obj['id']}", disabled=bloqueo_ui):
                nueva_lista = [x for x in saved_marcos if x.get("id") != m_obj["id"]]
                st.session_state.custom_marcos = nueva_lista
                guardar_config_local(custom_marcos=nueva_lista)
                st.session_state.flag_set_marco = MARCO_PLACEHOLDER
                st.rerun()
    elif marco_sel == "CUSTOM":
        new_m_name = st.text_input(
            "Nombre del marco personalizado (para guardarlo):" if st.session_state.lang == "es" else "Custom framework name (to save):",
            key="input_marco_custom_name",
            placeholder="Ej: Ingeniería en Audio · Mezcla / Lagree 1:1" if st.session_state.lang == "es" else "e.g., Audio Mixing / Lagree 1:1",
            disabled=bloqueo_ui
        )
        custom_criteria = st.text_area(
            t("lbl_custom_fw"),
            key="input_marco_custom",
            height=90,
            placeholder=t("ph_custom_fw"),
            disabled=bloqueo_ui
        )
        if st.button("💾 Guardar marco personalizado" if st.session_state.lang == "es" else "💾 Save custom framework", disabled=bloqueo_ui):
            if new_m_name.strip() and custom_criteria.strip():
                nuevo_m = {"id": f"m_{int(datetime.now().timestamp())}", "nombre": new_m_name.strip(), "criterios": custom_criteria.strip()}
                nueva_lista = list(saved_marcos) + [nuevo_m]
                st.session_state.custom_marcos = nueva_lista
                guardar_config_local(custom_marcos=nueva_lista)
                st.session_state.flag_set_marco = f"custom:{nuevo_m['id']}"
                st.session_state.flag_clear_custom_marco_inputs = True
                st.rerun()
            else:
                st.warning(t("err_custom_empty"))

    _lock_gen_rep = bloqueo_ui or (st.session_state.reporte_curricular_generado is not None)
    if st.session_state.reporte_curricular_generado is not None and not alerta_critica_activa:
        st.caption(t("hint_pending_rep"))
    if st.button(t("btn_gen_report"), type="secondary", disabled=_lock_gen_rep, **_STRETCH):
        if not nom_in.strip():
            st.error(t("err_no_name"))
        elif len(st.session_state.historial_observaciones) < 1:
            st.warning(t("err_report_min"))
        elif marco_sel == MARCO_PLACEHOLDER:
            st.warning(t("err_no_framework"))
        elif marco_sel == "CUSTOM" and not custom_criteria.strip():
            st.warning(t("err_custom_empty"))
        else:
            modelo_rep = resolver_modelo_ollama(st.session_state.get("modelo_activo", "prisma-engine-4b"), st.session_state.lang)
            if marco_sel in saved_map:
                fw_nombre = saved_map[marco_sel]["nombre"]
                guia_fw = f"Align the synthesis strictly to these custom criteria ({fw_nombre}):\n{saved_map[marco_sel]['criterios']}"
                marco_slug_key = limpiar_cadena(fw_nombre)[:24]
            else:
                fw_nombre = MARCOS_CURRICULARES[marco_sel][st.session_state.lang]
                guia_fw = MARCOS_CURRICULARES[marco_sel]["guia"]
                marco_slug_key = marco_sel
                if marco_sel == "IB":
                    if nivel_in in (NIVELES_CANON[1], NIVELES_CANON[2]):
                        guia_fw += "\nNote: This student is in Primary/Early Years — reference IB PYP (PEP) only; do NOT mention CP or DP."
                    elif nivel_in == NIVELES_CANON[3]:
                        guia_fw += "\nNote: This student is in Lower Secondary — reference IB MYP (PAI) only; do NOT mention Career-related Programme (CP) or DP."
                    elif nivel_in == NIVELES_CANON[4]:
                        guia_fw += "\nNote: This student is in Upper Secondary — reference IB DP / CP appropriately."
                elif marco_sel == "CUSTOM":
                    guia_fw = f"{guia_fw}\nCRITERIOS INSTITUCIONALES DEL DOCENTE:\n{custom_criteria.strip()}"

            with st.spinner(t("spinner_report").format(fw=fw_nombre, model=modelo_rep)):
                try:
                    resumen_exp = compactar_expediente_para_reporte(
                        nom_in, nivel_efectivo, materia_in, grp_in,
                        st.session_state.valores_db,
                        st.session_state.historial_observaciones
                    )
                    lang_rep = "ESPAÑOL" if st.session_state.lang == "es" else "ENGLISH"

                    if st.session_state.lang == "en":
                        rep_system = (
                            f"You are a formative assessment and curricular writing specialist for Aula Viva® — PRISMA™. "
                            f"Write EXCLUSIVELY in ENGLISH a clear, humanistic, concise official progress report ready for a school portal or families. "
                            f"Do NOT include thinking steps, meta-commentary, or preambles; begin directly with the report content. "
                            f"Do NOT return JSON or code blocks; deliver clean prose with brief headings (##) and bullet points where helpful. "
                            f"STRICT ANTI-INVENTION RUBRIC RULE: Anchor every statement strictly to the evidence provided. If a rubric criterion, attribute, or table row has no factual classroom evidence in the record, explicitly state 'No direct classroom evidence recorded yet'; NEVER invent facts, scores, behaviors, or arbitrary numerical grades to fill empty rubric fields. "
                            f"ETHICS OF CARE RULE: YELLOW and RED educability indicators reflect biopsychosocial conditions (somatic fatigue, pain, partial nutrition, or household care load), NEVER misconduct or moral failure. If an emotional outburst occurred under a yellow or red baseline, contextualize it explicitly with empathy—noting that the recorded strain may have contributed—without stigmatizing the student. Avoid clinical or alarmist labels (such as 'High Risk'); describe yellow/red states in humane educational language (such as 'elevated somatic or personal strain'), reserving risk terminology exclusively for critical safeguarding alerts.\n\n"
                            f"REQUESTED CURRICULAR FRAMEWORK ({fw_nombre}):\n{guia_fw}"
                        )
                        rep_prompt = (
                            f"Reporting period: {periodo_in or 'Current'}\n\n"
                            f"ACCUMULATED STUDENT RECORD:\n{resumen_exp}\n\n"
                            f"Draft the official formative report now in natural ENGLISH aligned to {fw_nombre}."
                        )
                    else:
                        rep_system = (
                            f"Eres un especialista en evaluación formativa y redacción curricular de Aula Viva® — PRISMA™. "
                            f"Redacta EXCLUSIVAMENTE en {lang_rep} un reporte oficial, claro, humanista, conciso y listo para entregar en plataforma escolar o a familias. "
                            f"NO incluyas proceso de pensamiento, análisis previo ni preámbulos; empieza directamente con el contenido del reporte. "
                            f"NO devuelvas JSON ni bloques de código; entrega prosa clara con subtítulos breves (##) y viñetas donde aporte legibilidad. "
                            f"REGLA ESTRICTA ANTI-INVENCIÓN EN RÚBRICAS: Ancla cada afirmación únicamente a las evidencias provistas. Si un criterio, rubro o fila de la rúbrica no cuenta con evidencia factual registrada en el expediente, indica explícitamente 'Sin evidencia directa registrada aún'; JAMÁS inventes hechos, puntajes, conductas ni calificaciones numéricas arbitrarias para rellenar espacios vacíos. "
                            f"REGLA DE ÉTICA DEL CUIDADO: Los semáforos AMARILLO y ROJO reflejan condiciones de educabilidad (fatiga somática, dolor, alimentación parcial o carga doméstica), JAMÁS mala conducta ni fallas morales. Si existió un episodio de frustración o desborde bajo semáforo amarillo o rojo, contextualízalo explícitamente con empatía señalando que la vulnerabilidad registrada pudo alimentar dicho episodio, sin estigmatizar al estudiante. Evita terminología clínica o alarmista (como 'High Risk' o 'alto riesgo'); describe los estados amarillo o rojo en lenguaje educativo y humano (como 'desgaste somático o personal elevado'), reservando lenguaje de riesgo únicamente para alertas críticas.\n\n"
                            f"MARCO CURRICULAR SOLICITADO ({fw_nombre}):\n{guia_fw}"
                        )
                        rep_prompt = (
                            f"Periodo evaluativo: {periodo_in or 'Actual'}\n\n"
                            f"EXPEDIENTE ACUMULADO DEL ESTUDIANTE:\n{resumen_exp}\n\n"
                            f"Redacta ahora el informe oficial en {lang_rep} alineado a {fw_nombre}."
                        )

                    resp_rep = post_ollama_generate(
                        {
                            "model": modelo_rep,
                            "system": rep_system,
                            "prompt": rep_prompt,
                            "think": False,
                            "options": {"temperature": 0.2, "num_predict": 3072, "num_ctx": 8192},
                            "stream": False
                        },
                        timeout=180
                    )
                    if resp_rep.status_code == 200:
                        texto_gen = limpiar_salida_llm(resp_rep.json().get("response", ""))
                        st.session_state.reporte_version = st.session_state.get("reporte_version", 0) + 1
                        st.session_state.reporte_curricular_generado = {
                            "version": st.session_state.reporte_version,
                            "marco_key": marco_slug_key,
                            "marco_nombre": fw_nombre,
                            "periodo": periodo_in,
                            "lang": st.session_state.lang,
                            "texto": texto_gen
                        }
                        st.rerun()
                    else:
                        st.error(f"⚠️ HTTP {resp_rep.status_code} (Ollama).")
                except Exception as e:
                    st.error(f"⚠️ Error Ollama: {e}")

    if st.session_state.reporte_curricular_generado and not alerta_critica_activa:
        rep_obj = st.session_state.reporte_curricular_generado
        with st.container(border=True):
            st.markdown(t("report_ready_title"))
            rep_ver = rep_obj.get("version", 0)
            texto_editado = st.text_area(
                t("report_copy_label"),
                value=rep_obj["texto"],
                height=280,
                key=f"editor_reporte_curricular_{rep_ver}",
                disabled=bloqueo_ui
            )
            st.session_state.reporte_curricular_generado["texto"] = texto_editado

            mat_rep_slug = f"_{limpiar_cadena(materia_in)}" if str(materia_in or "").strip() else ""
            base_rep_fn = f"{datetime.now().strftime('%y%m%d')}_{limpiar_cadena(nom_in)}{mat_rep_slug}_{rep_obj['marco_key']}_PRISMA"
            col_rd1, col_rd2, col_rd3 = st.columns([0.38, 0.36, 0.26])
            with col_rd1:
                if DOCX_DISPONIBLE:
                    docx_bytes = generar_docx_reporte(
                        nom_in, mat_in, grp_in, nivel_efectivo, materia_in,
                        rep_obj["marco_nombre"], rep_obj["periodo"],
                        texto_editado, st.session_state.valores_db, rep_obj.get("lang", st.session_state.lang)
                    )
                    st.download_button(
                        label=t("btn_dl_docx"),
                        data=docx_bytes,
                        file_name=f"{base_rep_fn}.docx",
                        mime="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                        type="primary",
                        disabled=bloqueo_ui,
                        **_STRETCH
                    )
                else:
                    st.warning(t("docx_missing"))
            with col_rd2:
                if PDF_DISPONIBLE:
                    pdf_bytes = generar_pdf_reporte(
                        nom_in, mat_in, grp_in, nivel_efectivo, materia_in,
                        rep_obj["marco_nombre"], rep_obj["periodo"],
                        texto_editado, st.session_state.valores_db, rep_obj.get("lang", st.session_state.lang)
                    )
                    st.download_button(
                        label=t("btn_dl_pdf"),
                        data=pdf_bytes,
                        file_name=f"{base_rep_fn}.pdf",
                        mime="application/pdf",
                        type="secondary",
                        disabled=bloqueo_ui,
                        **_STRETCH
                    )
                else:
                    st.warning(t("pdf_missing"))
            with col_rd3:
                if st.button(t("btn_clear_report"), disabled=bloqueo_ui, **_STRETCH):
                    st.session_state.reporte_curricular_generado = None
                    st.rerun()


# --- COLUMNA DERECHA: ESPEJO METACOGNITIVO Y RADAR (FONDO TRANSPARENTE ADAPTABLE) ---
with col_der:
    st.markdown('<div class="sticky-radar-container">', unsafe_allow_html=True)
    st.subheader(t("radar_header"))

    tiene_ciclos_previos = any(obs.get("tipo") == "TABULA_RASA" for obs in st.session_state.historial_observaciones)
    label_historico = t("hist_chk") if es_admin else f"{t('hist_chk')} 🔒"

    col_vis1, col_vis2 = st.columns([0.58, 0.42], vertical_alignment="center")
    with col_vis1:
        modo_vis_key = st.radio(
            "Vis",
            options=["all", "custom"],
            format_func=lambda k: t("vis_all") if k == "all" else t("vis_custom"),
            horizontal=True,
            key="modo_vis_key",
            disabled=bloqueo_ui,
            label_visibility="collapsed"
        )
    with col_vis2:
        ver_historico = st.checkbox(
            label_historico,
            disabled=not (es_admin and tiene_ciclos_previos) or bloqueo_ui,
            value=False,
            help=t("hist_chk_help")
        )

    nombre_tit = st.session_state.input_nombre.strip()
    grupo_tit = st.session_state.input_grupo.strip()
    if nombre_tit and grupo_tit:
        id_estudiante = f"{nombre_tit} ({grupo_tit})"
    elif nombre_tit:
        id_estudiante = nombre_tit
    elif grupo_tit:
        id_estudiante = grupo_tit
    else:
        id_estudiante = ""

    titulo_radar_unico = f"{t('radar_map_title')} — {id_estudiante}" if id_estudiante else t("radar_map_title")

    valores_live = {eje: float(st.session_state.valores_db[eje]) for eje in EJE_NOMBRES}
    ejes_etiquetados = [FORMATO_EJES_RADAR[st.session_state.lang][eje] for eje in EJE_NOMBRES]
    angles_8 = list(range(0, 360, 45)) + [360]
    angles_360 = np.linspace(0, 360, 361)

    hitos_activos = []
    paso_tabula = False
    for obs in st.session_state.historial_observaciones:
        if obs.get("tipo") == "TABULA_RASA":
            paso_tabula = True
            continue
        if paso_tabula or not tiene_ciclos_previos:
            hitos_activos.append(obs)

    hitos_a_dibujar = st.session_state.historial_observaciones if (ver_historico and es_admin) else hitos_activos

    deltas_p_tot_calc = obtener_deltas_ia_pendientes()
    todos_vectores = [list(valores_live.values())]
    for obs in hitos_a_dibujar:
        if "vector_snapshot" in obs:
            todos_vectores.append([float(obs["vector_snapshot"].get(eje, 0.0)) for eje in EJE_NOMBRES])
    if st.session_state.analisis_pendiente and not alerta_critica_activa:
        todos_vectores.append([round(valores_live[eje] + deltas_p_tot_calc.get(eje, 0.0), 1) for eje in EJE_NOMBRES])
    if st.session_state.previsualizacion_manual and not alerta_critica_activa:
        todos_vectores.append([
            round(valores_live[eje] + deltas_p_tot_calc.get(eje, 0.0) + st.session_state.previsualizacion_manual.get(eje, 0.0), 1)
            for eje in EJE_NOMBRES
        ])

    max_valor_global = max([val for vec in todos_vectores for val in vec] + [0.0])
    limite_radar = 6.0 if max_valor_global <= 6.0 else (12.0 if max_valor_global <= 12.0 else (18.0 if max_valor_global <= 18.0 else 24.0))

    fig = go.Figure()

    def agregar_orbita_circular(fig_obj, r_val, nombre, color="rgba(148, 163, 184, 0.55)", width=1.4, dash="solid"):
        fig_obj.add_trace(go.Scatterpolar(
            r=[r_val] * 361,
            theta=angles_360,
            mode="lines",
            line=dict(color=color, width=width, dash=dash),
            name=nombre,
            hoverinfo="skip"
        ))

    agregar_orbita_circular(fig, 0.0, t("orb_0"), color="rgba(148, 163, 184, 0.85)", width=1.8)
    agregar_orbita_circular(fig, 6.0, t("orb_6"), color="rgba(148, 163, 184, 0.60)", width=1.6 if limite_radar == 6.0 else 1.2)
    if limite_radar >= 12.0:
        agregar_orbita_circular(fig, 12.0, t("orb_12"), color="rgba(148, 163, 184, 0.60)", width=1.6 if limite_radar == 12.0 else 1.2)
    if limite_radar >= 18.0:
        agregar_orbita_circular(fig, 18.0, t("orb_18"), color="rgba(148, 163, 184, 0.60)", width=1.6 if limite_radar == 18.0 else 1.2)
    if limite_radar >= 24.0:
        agregar_orbita_circular(fig, 24.0, t("orb_24"), color="rgba(148, 163, 184, 0.75)", width=1.6)

    num_hitos = len(hitos_a_dibujar)
    PALETA_COLORES = [
        ("rgba(236, 72, 153, 0.85)", "rgba(236, 72, 153, 0.14)"),
        ("rgba(168, 85, 247, 0.85)", "rgba(168, 85, 247, 0.16)"),
        ("rgba(59, 130, 246, 0.90)", "rgba(59, 130, 246, 0.18)"),
        ("rgba(16, 185, 129, 0.90)", "rgba(16, 185, 129, 0.20)"),
        ("rgba(99, 102, 241, 1.00)", "rgba(99, 102, 241, 0.32)")
    ]

    sin_staging = (st.session_state.analisis_pendiente is None and st.session_state.previsualizacion_manual is None)

    HERO_SEG_COLORS = [
        "#9333EA", "#7C3AED", "#4F46E5", "#2563EB",
        "#0284C7", "#0891B2", "#0D9488", "#16A34A",
        "#65A30D", "#CA8A04", "#D97706", "#EA580C",
        "#DC2626", "#E11D48", "#C026D3", "#A855F7"
    ]

    def agregar_poligono_hero(fig_obj, vals_8, nombre, fill=True, dash="solid", width=3.0):
        # 1) Relleno translúcido + puntos semánticos (azul = 0.0 dB, verde = cualquier cambio) + hover/leyenda
        m_colors = ["#16A34A" if abs(v) > 0.01 else "#3B82F6" for v in vals_8]
        fig_obj.add_trace(go.Scatterpolar(
            r=vals_8 + [vals_8[0]],
            theta=angles_8,
            mode="markers+lines",
            fill="toself" if fill else "none",
            fillcolor="rgba(99, 102, 241, 0.16)",
            line=dict(color="rgba(147, 51, 234, 0.01)", width=0.5),
            marker=dict(size=7.5, color=m_colors + [m_colors[0]]),
            name=nombre,
            hovertemplate="<b>%{r:+.1f} dB</b><extra></extra>"
        ))
        # 2) Contorno espectral Hero en 16 tramos rectos colineales (2 por arista)
        for idx_e in range(8):
            r1_v, r2_v = vals_8[idx_e], vals_8[(idx_e + 1) % 8]
            a1_deg, a2_deg = idx_e * 45.0, ((idx_e + 1) % 8) * 45.0
            rho1, rho2 = max(0.0, r1_v + 6.0), max(0.0, r2_v + 6.0)
            x1, y1 = rho1 * np.cos(np.radians(a1_deg)), rho1 * np.sin(np.radians(a1_deg))
            x2, y2 = rho2 * np.cos(np.radians(a2_deg)), rho2 * np.sin(np.radians(a2_deg))
            xm, ym = (x1 + x2) / 2.0, (y1 + y2) / 2.0
            rm_v = float(np.hypot(xm, ym)) - 6.0
            am_deg = float(np.degrees(np.arctan2(ym, xm)) % 360.0)
            for sub_i, (ra, aa, rb, ab) in enumerate(((r1_v, a1_deg, rm_v, am_deg), (rm_v, am_deg, r2_v, a2_deg))):
                fig_obj.add_trace(go.Scatterpolar(
                    r=[ra, rb],
                    theta=[aa, ab],
                    mode="lines",
                    line=dict(color=HERO_SEG_COLORS[(idx_e * 2 + sub_i) % len(HERO_SEG_COLORS)], width=width, dash=dash),
                    showlegend=False,
                    hoverinfo="skip"
                ))

    if modo_vis_key == "all":
        if num_hitos > 0:
            for i, obs in enumerate(hitos_a_dibujar):
                v_snap = obs.get("vector_snapshot", valores_live)
                vals = [float(v_snap.get(eje, 0.0)) for eje in EJE_NOMBRES]
                color_line, _ = PALETA_COLORES[i % len(PALETA_COLORES)]
                is_last = (i == num_hitos - 1) and sin_staging
                tipo_hito = obs.get("tipo", "IA")
                tag_tipo = "PRISMA" if tipo_hito == "IA" else ("Manual" if tipo_hito == "MANUAL" else ("Alert" if tipo_hito == "ALERTA_CRITICA" else "Meta"))
                if is_last:
                    agregar_poligono_hero(fig, vals, f"#{i+1} [{tag_tipo}]", fill=True, dash="solid", width=3.0)
                else:
                    fig.add_trace(go.Scatterpolar(
                        r=vals + [vals[0]],
                        theta=angles_8,
                        fill="none",
                        line=dict(color=color_line, width=1.8, dash="dot"),
                        marker=dict(size=5, color=color_line),
                        name=f"#{i+1} [{tag_tipo}]",
                        hovertemplate="<b>%{r:+.1f} dB</b><extra></extra>"
                    ))
        else:
            vals = [valores_live[eje] for eje in EJE_NOMBRES]
            agregar_poligono_hero(fig, vals, t("radar_current"), fill=sin_staging, dash="solid", width=3.0)
    else:
        if num_hitos > 0:
            def _etiqueta_tipo_hito(tipo_h):
                return "PRISMA" if tipo_h == "IA" else ("Manual" if tipo_h == "MANUAL" else ("Alert" if tipo_h == "ALERTA_CRITICA" else "Meta"))

            opciones_hitos = [
                f"#{i+1} [{_etiqueta_tipo_hito(obs.get('tipo', 'IA'))}]"
                + (f" {obs.get('titulo_hito').strip()}" if str(obs.get('titulo_hito', '') or '').strip() else "")
                + f" — {obs.get('timestamp', '')}"
                for i, obs in enumerate(hitos_a_dibujar)
            ]
            hitos_seleccionados = st.multiselect(
                t("radar_multiselect"),
                options=opciones_hitos,
                default=[opciones_hitos[-1]],
                disabled=bloqueo_ui
            )
            for idx_pos, idx_str in enumerate(hitos_seleccionados):
                i = int(idx_str.split("#")[1].split(" ")[0]) - 1
                obs = hitos_a_dibujar[i]
                v_snap = obs.get("vector_snapshot", valores_live)
                vals = [float(v_snap.get(eje, 0.0)) for eje in EJE_NOMBRES]
                if idx_pos == len(hitos_seleccionados) - 1 and sin_staging:
                    agregar_poligono_hero(fig, vals, f"#{i+1}", fill=True, dash="solid", width=2.8)
                else:
                    color_line, color_fill = PALETA_COLORES[i % len(PALETA_COLORES)]
                    fig.add_trace(go.Scatterpolar(
                        r=vals + [vals[0]],
                        theta=angles_8,
                        fill="none",
                        line=dict(color=color_line, width=2.0, dash="dot"),
                        marker=dict(size=5, color=color_line),
                        name=f"#{i+1}",
                        hovertemplate="<b>%{r:+.1f} dB</b><extra></extra>"
                    ))
        else:
            vals = [valores_live[eje] for eje in EJE_NOMBRES]
            agregar_poligono_hero(fig, vals, t("radar_current"), fill=sin_staging, dash="solid", width=3.0)

    deltas_p_tot = obtener_deltas_ia_pendientes()
    if st.session_state.analisis_pendiente and not alerta_critica_activa:
        vals_proy = [round(valores_live[eje] + deltas_p_tot.get(eje, 0.0), 1) for eje in EJE_NOMBRES]
        agregar_poligono_hero(
            fig, vals_proy, t("radar_prev_ia"),
            fill=(not st.session_state.previsualizacion_manual),
            dash="dot", width=2.8
        )

    if st.session_state.previsualizacion_manual and not alerta_critica_activa:
        vals_man = [round(valores_live[eje] + deltas_p_tot.get(eje, 0.0) + st.session_state.previsualizacion_manual.get(eje, 0.0), 1) for eje in EJE_NOMBRES]
        agregar_poligono_hero(
            fig, vals_man, t("radar_prev_man"),
            fill=True, dash="dash", width=3.0
        )

    tick_vals_2db = list(range(-6, int(limite_radar) + 1, 2))
    tick_map = {0: "0 dB (1x)", 6: "+6 dB (2x)", 12: "+12 dB (4x)", 18: "+18 dB (8x)", 24: "+24 dB (16x)"}
    tick_texts_2db = [tick_map.get(tv, "") for tv in tick_vals_2db]

    fig.update_layout(
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
        dragmode=False,
        modebar=dict(bgcolor="rgba(0,0,0,0)", color="#64748B", activecolor="#6366F1"),
        title=dict(
            text=f"<b>{titulo_radar_unico}</b>",
            x=0.5,
            xanchor="center",
            y=0.98,
            yanchor="top",
            font=dict(size=17, color="#64748B")
        ),
        uirevision=f"radar_{limite_radar}_{st.session_state.lang}",
        polar=dict(
            bgcolor="rgba(148, 163, 184, 0.08)",
            domain=dict(x=[0.09, 0.91], y=[0.06, 0.89]),
            gridshape="circular",
            radialaxis=dict(
                visible=True,
                range=[-6, limite_radar],
                autorange=False,
                tickvals=tick_vals_2db,
                ticktext=tick_texts_2db,
                angle=22.5,
                gridcolor="rgba(148, 163, 184, 0.35)",
                gridwidth=0.8,
                tickfont=dict(size=9, color="#94A3B8")
            ),
            angularaxis=dict(
                tickmode="array",
                tickvals=list(range(0, 360, 45)),
                ticktext=ejes_etiquetados,
                tickfont=dict(size=10.5, color="#64748B"),
                rotation=90,
                direction="clockwise",
                gridcolor="rgba(148, 163, 184, 0.25)",
                linecolor="rgba(148, 163, 184, 0.45)"
            )
        ),
        showlegend=True,
        legend=dict(
            orientation="h",
            yanchor="bottom",
            y=-0.14,
            xanchor="center",
            x=0.5,
            font=dict(size=10.0, color="#64748B"),
            bgcolor="rgba(0,0,0,0)"
        ),
        height=495,
        margin=dict(l=64, r=64, t=48, b=56)
    )

    st.plotly_chart(
        fig,
        **_PLOTLY_STRETCH,
        theme="streamlit",
        config={
            "displayModeBar": True,
            "displaylogo": False,
            "modeBarButtonsToRemove": [
                "zoom2d", "pan2d", "select2d", "lasso2d",
                "zoomIn2d", "zoomOut2d", "autoScale2d", "resetScale2d"
            ],
            "toImageButtonOptions": {
                "format": "png",
                "filename": f"PRISMA_R8_{limpiar_cadena(id_estudiante) if id_estudiante else 'Mapa'}",
                "height": 900,
                "width": 900,
                "scale": 2
            },
            "scrollZoom": False
        }
    )

    st.markdown('</div>', unsafe_allow_html=True)


# --- PIE DISCRETO: ALCANCE PEDAGÓGICO E IDENTIDAD ---
st.markdown(
    f"<div class='prisma-footer'>"
    f"<p class='prisma-footer-scope'>{t('scope_notice')}</p>"
    f"<div class='prisma-footer-brand-row'>{KHEPER_FOOTER_SVG}<span class='prisma-footer-brand'>{t('footer_brand')}</span></div>"
    f"</div>",
    unsafe_allow_html=True
)

# --- DESPLIEGUE DE DIÁLOGOS ---
if st.session_state.mostrar_modal_resguardo and st.session_state.input_nombre.strip() and not st.session_state.analisis_pendiente and not st.session_state.previsualizacion_manual and not st.session_state.meta_analisis_pendiente:
    modal_exportar_resguardo(
        st.session_state.input_nombre,
        st.session_state.input_matricula,
        st.session_state.input_grupo,
        (st.session_state.input_nivel_custom.strip() if st.session_state.input_nivel == NIVEL_CUSTOM_KEY else st.session_state.input_nivel),
        st.session_state.input_materia
    )
elif st.session_state.mostrar_modal_confirmar_reiniciar:
    modal_confirmar_reiniciar()
