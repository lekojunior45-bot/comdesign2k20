"""
Commission Design Promo 2K20 — Application multi-agents (v15 - Migration Supabase)
Agents : LK (DA, bleu) · Junior (Planning, vert)
Utilisateurs : Designer (violet) · Candidat (bleu clair)
Charte graphique Studio LK v2.2

CHANGEMENTS v15 :
- Remplacement du filesystem éphémère par Supabase (PostgreSQL + Storage)
- Les données persistent entre redémarrages Streamlit Cloud
- Les photos/logos sont stockés dans Supabase Storage
- Fallback gracieux si Supabase indisponible
"""
import streamlit as st
import pandas as pd
import os, json, uuid, base64, zipfile, io, re, hmac, hashlib, time
import urllib.request
from datetime import datetime, timedelta
from groq import Groq
from pathlib import Path

try:
    import extra_streamlit_components as stx
    COOKIES_AVAILABLE = True
except ImportError:
    COOKIES_AVAILABLE = False

# ══════════════════════════════════════════
# SUPABASE CLIENT
# ══════════════════════════════════════════
try:
    from supabase import create_client, Client
    SUPABASE_AVAILABLE = True
except ImportError:
    SUPABASE_AVAILABLE = False

@st.cache_resource
def get_supabase():
    """Retourne le client Supabase (mis en cache pour ne pas recréer à chaque rerun)."""
    if not SUPABASE_AVAILABLE:
        return None
    url = get_secret_value("SUPABASE_URL")
    key = get_secret_value("SUPABASE_KEY")
    if not url or not key:
        return None
    try:
        return create_client(url, key)
    except Exception as e:
        st.error(f"❌ Connexion Supabase échouée : {e}")
        return None

# ══════════════════════════════════════════
# CHEMINS & CONFIG (conservés pour fallback local)
# ══════════════════════════════════════════
BASE_DIR   = Path(__file__).parent
DATA_DIR   = BASE_DIR / "data"
PHOTOS_DIR = DATA_DIR / "photos"
BRIEFS_DIR = DATA_DIR / "briefs"
DOCS_DIR   = DATA_DIR / "documents_designers"
IDEAS_FILE = DATA_DIR / "idees_designers.json"
CHARTE_FILE= DATA_DIR / "charte.md"
SUIVI_FILE = DATA_DIR / "suivi_livrables.json"
LOGS_FILE  = DATA_DIR / "logs_visiteurs.json"

LIVRABLES_LIST = [
    "charte_graphique", "backdrop", "affiche_bienvenue",
    "fond_salle", "cadre_photo", "template_candidat", "motion_affiches"
]
LIVRABLE_LABELS = {
    "charte_graphique": "Charte",
    "backdrop": "Backdrop",
    "affiche_bienvenue": "Affiche",
    "fond_salle": "Fond salle",
    "cadre_photo": "Cadre",
    "template_candidat": "Template",
    "motion_affiches": "Motion",
}

def get_secret_value(name, default=None):
    try:    return st.secrets.get(name, os.environ.get(name, default))
    except: return os.environ.get(name, default)

st.set_page_config(
    page_title="Commission Design — Promo 2K20",
    page_icon="🎓", layout="wide",
    initial_sidebar_state="expanded"
)

# ══════════════════════════════════════════
# AVATARS
# ══════════════════════════════════════════
def _b64svg(svg: str) -> str:
    return "data:image/svg+xml;base64," + base64.b64encode(svg.encode()).decode()

def avatar_lk():
    svg = (
        '<svg xmlns="http://www.w3.org/2000/svg" width="40" height="40" viewBox="0 0 40 40">'
        '<rect x="2" y="2" width="36" height="36" rx="8" fill="#0c4a6e" stroke="#0ea5e9" stroke-width="2"/>'
        '<line x1="10" y1="30" x2="30" y2="30" stroke="#38bdf8" stroke-width="2" stroke-linecap="round"/>'
        '<text x="20" y="21" text-anchor="middle" dominant-baseline="middle" '
        'font-family="Georgia,serif" font-size="14" font-weight="800" fill="#38bdf8">LK</text>'
        '</svg>'
    )
    return _b64svg(svg)

def avatar_junior():
    svg = (
        '<svg xmlns="http://www.w3.org/2000/svg" width="40" height="40" viewBox="0 0 40 40">'
        '<rect x="2" y="2" width="36" height="36" rx="8" fill="#065f46" stroke="#6ee7b7" stroke-width="2"/>'
        '<line x1="10" y1="30" x2="30" y2="30" stroke="#6ee7b7" stroke-width="2" stroke-linecap="round"/>'
        '<text x="20" y="21" text-anchor="middle" dominant-baseline="middle" '
        'font-family="Georgia,serif" font-size="14" font-weight="800" fill="#6ee7b7">Jr</text>'
        '</svg>'
    )
    return _b64svg(svg)

def avatar_designer():
    svg = (
        '<svg xmlns="http://www.w3.org/2000/svg" width="40" height="40" viewBox="0 0 40 40">'
        '<rect x="2" y="2" width="36" height="36" rx="8" fill="#7c3aed" stroke="#a78bfa" stroke-width="2"/>'
        '<line x1="10" y1="30" x2="30" y2="30" stroke="#a78bfa" stroke-width="2" stroke-linecap="round"/>'
        '<text x="20" y="21" text-anchor="middle" dominant-baseline="middle" '
        'font-family="Georgia,serif" font-size="14" font-weight="800" fill="#c4b5fd">DS</text>'
        '</svg>'
    )
    return _b64svg(svg)

def avatar_candidat():
    svg = (
        '<svg xmlns="http://www.w3.org/2000/svg" width="40" height="40" viewBox="0 0 40 40">'
        '<rect x="2" y="2" width="36" height="36" rx="8" fill="#0284c7" stroke="#7dd3fc" stroke-width="2"/>'
        '<line x1="10" y1="30" x2="30" y2="30" stroke="#7dd3fc" stroke-width="2" stroke-linecap="round"/>'
        '<text x="20" y="21" text-anchor="middle" dominant-baseline="middle" '
        'font-family="Georgia,serif" font-size="14" font-weight="800" fill="#bae6fd">C</text>'
        '</svg>'
    )
    return _b64svg(svg)

AVT_LK   = avatar_lk()
AVT_JR   = avatar_junior()
AVT_DSGN = avatar_designer()
AVT_CAND = avatar_candidat()

# ══════════════════════════════════════════
# LOGS VISITEURS — Supabase
# ══════════════════════════════════════════
def log_visiteur(role: str, action: str, details: str = ""):
    """Enregistre dans Supabase, fallback JSON local."""
    sb = get_supabase()
    if sb:
        try:
            sb.table("logs_visiteurs").insert({
                "timestamp": datetime.now().isoformat(),
                "role": role,
                "action": action,
                "details": details[:500],
                "session_id": st.session_state.get("session_id", str(uuid.uuid4())[:8])
            }).execute()
            return
        except Exception:
            pass
    # Fallback local
    logs = []
    if LOGS_FILE.exists():
        try:
            with open(LOGS_FILE, "r") as f: logs = json.load(f)
        except: pass
    logs.append({
        "timestamp": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "role": role, "action": action, "details": details,
        "session_id": st.session_state.get("session_id", str(uuid.uuid4())[:8])
    })
    if len(logs) > 500: logs = logs[-500:]
    try:
        with open(LOGS_FILE, "w") as f: json.dump(logs, f, indent=2)
    except: pass

def get_stats_visiteurs() -> dict:
    """Statistiques depuis Supabase, fallback local."""
    sb = get_supabase()
    logs = []
    if sb:
        try:
            res = sb.table("logs_visiteurs").select("*").order("timestamp", desc=True).limit(500).execute()
            logs = res.data or []
        except: pass
    if not logs and LOGS_FILE.exists():
        try:
            with open(LOGS_FILE, "r") as f: logs = json.load(f)
        except: pass

    stats = {
        "total_visites": len(logs),
        "par_role": {},
        "dernieres_actions": logs[:20] if logs else [],
        "heures_affluence": {}
    }
    for log in logs:
        role = log.get("role", "inconnu")
        stats["par_role"][role] = stats["par_role"].get(role, 0) + 1
        ts = log.get("timestamp", "")
        heure = ts[11:13] if len(ts) > 11 else "?"
        stats["heures_affluence"][heure] = stats["heures_affluence"].get(heure, 0) + 1
    return stats

# ══════════════════════════════════════════
# INITIALISATION FICHIERS LOCAUX (briefs, charte, suivi)
# Ces fichiers sont générés à la volée — pas de données candidats ici
# ══════════════════════════════════════════
def init_data_files():
    for d in [DATA_DIR, PHOTOS_DIR, BRIEFS_DIR, DOCS_DIR]:
        d.mkdir(exist_ok=True)
    if not SUIVI_FILE.exists():
        with open(SUIVI_FILE, "w") as f:
            json.dump({k: "non commencé" for k in LIVRABLES_LIST}, f)
    if not CHARTE_FILE.exists():
        with open(CHARTE_FILE, "w") as f:
            f.write("# Charte Graphique\n\n*En attente*")
    if not IDEAS_FILE.exists():
        with open(IDEAS_FILE, "w", encoding="utf-8") as f:
            json.dump([], f, ensure_ascii=False)
    if not LOGS_FILE.exists():
        with open(LOGS_FILE, "w") as f:
            json.dump([], f)

init_data_files()

# ══════════════════════════════════════════
# CANDIDATS — SUPABASE (avec fallback CSV local)
# ══════════════════════════════════════════
CANDIDATS_FILE = DATA_DIR / "candidats.csv"
CANDIDATS_COLS = ["id","nom","prenom","telephone","matricule","sujet_memoire","jour","heure",
                   "photo_backdrop_url","photo_flyer_url","logos_urls","photo_url","logo_url","statut"]

def parse_logos_urls(raw) -> list:
    """Parse le champ logos_urls (JSON string) en liste Python."""
    if raw is None: return []
    if isinstance(raw, list): return raw
    try:
        parsed = json.loads(raw)
        return parsed if isinstance(parsed, list) else []
    except (json.JSONDecodeError, TypeError):
        return []

def normaliser_telephone(tel) -> str:
    if tel is None: return ""
    texte = str(tel).strip()
    if texte.lower() == "nan": return ""
    return re.sub(r"\s+", "", texte)

def upload_image_supabase(image_bytes: bytes, filename: str, bucket: str = "photos") -> str:
    """Upload une image vers Supabase Storage et retourne l'URL publique."""
    sb = get_supabase()
    if not sb or not image_bytes:
        return ""
    try:
        # Supprimer si existe déjà (évite les conflits)
        try:
            sb.storage.from_(bucket).remove([filename])
        except:
            pass
        sb.storage.from_(bucket).upload(
            path=filename,
            file=image_bytes,
            file_options={"content-type": "image/jpeg", "upsert": "true"}
        )
        # Récupérer l'URL publique
        url_data = sb.storage.from_(bucket).get_public_url(filename)
        return url_data if isinstance(url_data, str) else str(url_data)
    except Exception as e:
        st.warning(f"⚠️ Upload image échoué : {e}")
        return ""

def charger_candidats() -> pd.DataFrame:
    """Charge depuis Supabase, fallback CSV local."""
    sb = get_supabase()
    if sb:
        try:
            res = sb.table("candidats").select("*").order("created_at", desc=False).execute()
            if res.data:
                df = pd.DataFrame(res.data)
                # Harmoniser les colonnes
                for col in ["photo_url", "logo_url"]:
                    if col not in df.columns:
                        df[col] = ""
                # Compatibilité : anciens champs photo_path → photo_url
                if "photo_path" in df.columns and "photo_url" in df.columns:
                    df["photo_url"] = df["photo_url"].fillna("").where(df["photo_url"] != "", df["photo_path"].fillna(""))
                return df
            return pd.DataFrame(columns=CANDIDATS_COLS)
        except Exception as e:
            st.warning(f"⚠️ Lecture Supabase échouée, fallback local : {e}")

    # Fallback CSV
    if CANDIDATS_FILE.exists():
        try:
            return pd.read_csv(CANDIDATS_FILE, dtype={"telephone": str, "matricule": str}, keep_default_na=False)
        except:
            pass
    return pd.DataFrame(columns=CANDIDATS_COLS)

def sauver_candidats(df: pd.DataFrame):
    """Sauvegarde sur CSV local (utilisé pour la compatibilité des anciennes fonctions)."""
    if "telephone" in df.columns:
        df["telephone"] = df["telephone"].apply(normaliser_telephone)
    df.to_csv(CANDIDATS_FILE, index=False)

def ajouter_candidat(nom, prenom, telephone, matricule, sujet,
                     photo_backdrop_bytes=None, photo_flyer_bytes=None, logos_bytes_list=None):
    """Ajoute un candidat dans Supabase, fallback CSV.
    photo_backdrop_bytes : photo principale (obligatoire côté UI)
    photo_flyer_bytes    : photo dédiée au flyer (optionnelle — reprend le backdrop si absente)
    logos_bytes_list     : liste de bytes, un ou plusieurs logos (optionnel)
    """
    telephone = normaliser_telephone(telephone)
    nid = str(uuid.uuid4())[:8]
    logos_bytes_list = logos_bytes_list or []

    sb = get_supabase()
    photo_backdrop_url, photo_flyer_url, logos_urls = "", "", []

    if sb:
        if photo_backdrop_bytes:
            photo_backdrop_url = upload_image_supabase(photo_backdrop_bytes, f"{nid}_backdrop.jpg", "photos")
        if photo_flyer_bytes:
            photo_flyer_url = upload_image_supabase(photo_flyer_bytes, f"{nid}_flyer.jpg", "photos")
        else:
            photo_flyer_url = photo_backdrop_url  # même photo par défaut
        for idx, lb in enumerate(logos_bytes_list):
            url = upload_image_supabase(lb, f"{nid}_logo_{idx}.jpg", "photos")
            if url: logos_urls.append(url)

        try:
            sb.table("candidats").insert({
                "id": nid, "nom": nom, "prenom": prenom,
                "telephone": telephone, "matricule": matricule,
                "sujet_memoire": sujet, "jour": "", "heure": "",
                "photo_backdrop_url": photo_backdrop_url,
                "photo_flyer_url": photo_flyer_url,
                "logos_urls": json.dumps(logos_urls),
                "photo_url": photo_backdrop_url,   # rétro-compatibilité
                "logo_url": logos_urls[0] if logos_urls else "",
                "statut": "en attente"
            }).execute()
            return nid
        except Exception as e:
            st.error(f"❌ Erreur Supabase : {e}")

    # Fallback local
    photo_backdrop_path, photo_flyer_path, logos_paths = "", "", []
    if photo_backdrop_bytes:
        photo_backdrop_path = str(PHOTOS_DIR / f"{nid}_backdrop.jpg")
        with open(photo_backdrop_path, "wb") as f: f.write(photo_backdrop_bytes)
    if photo_flyer_bytes:
        photo_flyer_path = str(PHOTOS_DIR / f"{nid}_flyer.jpg")
        with open(photo_flyer_path, "wb") as f: f.write(photo_flyer_bytes)
    else:
        photo_flyer_path = photo_backdrop_path
    for idx, lb in enumerate(logos_bytes_list):
        p = str(PHOTOS_DIR / f"{nid}_logo_{idx}.jpg")
        with open(p, "wb") as f: f.write(lb)
        logos_paths.append(p)

    df = charger_candidats()
    df = pd.concat([df, pd.DataFrame([{
        "id": nid, "nom": nom, "prenom": prenom,
        "telephone": telephone, "matricule": matricule,
        "sujet_memoire": sujet, "jour": "", "heure": "",
        "photo_backdrop_url": photo_backdrop_path,
        "photo_flyer_url": photo_flyer_path,
        "logos_urls": json.dumps(logos_paths),
        "photo_url": photo_backdrop_path, "logo_url": logos_paths[0] if logos_paths else "",
        "statut": "en attente"
    }])], ignore_index=True)
    sauver_candidats(df)
    return nid

def modifier_candidat(telephone_original, nom, prenom, telephone, matricule, sujet,
                       new_photo_backdrop_bytes=None, new_photo_flyer_bytes=None,
                       new_logos_bytes_list=None, remove_logos=False):
    """Modifie un candidat dans Supabase, fallback CSV.
    new_logos_bytes_list : si fourni (non vide), REMPLACE tous les logos existants.
    remove_logos : si True, supprime tous les logos sans en re-fournir.
    """
    telephone_original = normaliser_telephone(telephone_original)
    telephone = normaliser_telephone(telephone)
    new_logos_bytes_list = new_logos_bytes_list or []

    sb = get_supabase()
    if sb:
        try:
            res = sb.table("candidats").select("*").eq("telephone", telephone_original).execute()
            if not res.data: return False
            cand = res.data[-1]
            cand_id = cand["id"]

            updates = {
                "nom": nom, "prenom": prenom,
                "telephone": telephone, "matricule": matricule,
                "sujet_memoire": sujet
            }

            if new_photo_backdrop_bytes:
                url = upload_image_supabase(new_photo_backdrop_bytes, f"{cand_id}_backdrop.jpg", "photos")
                if url:
                    updates["photo_backdrop_url"] = url
                    updates["photo_url"] = url

            if new_photo_flyer_bytes:
                url = upload_image_supabase(new_photo_flyer_bytes, f"{cand_id}_flyer.jpg", "photos")
                if url: updates["photo_flyer_url"] = url

            if remove_logos:
                updates["logos_urls"] = json.dumps([])
                updates["logo_url"] = ""
            elif new_logos_bytes_list:
                logos_urls = []
                for idx, lb in enumerate(new_logos_bytes_list):
                    url = upload_image_supabase(lb, f"{cand_id}_logo_{idx}.jpg", "photos")
                    if url: logos_urls.append(url)
                updates["logos_urls"] = json.dumps(logos_urls)
                updates["logo_url"] = logos_urls[0] if logos_urls else ""

            sb.table("candidats").update(updates).eq("id", cand_id).execute()
            return True
        except Exception as e:
            st.error(f"❌ Erreur modification Supabase : {e}")

    # Fallback local
    df = charger_candidats()
    mask = df["telephone"].apply(normaliser_telephone) == telephone_original
    if not mask.any(): return False
    idx = df[mask].index[-1]

    df.at[idx, "nom"] = nom
    df.at[idx, "prenom"] = prenom
    df.at[idx, "telephone"] = telephone
    df.at[idx, "matricule"] = matricule
    df.at[idx, "sujet_memoire"] = sujet

    cand_id = str(df.at[idx, "id"])
    if new_photo_backdrop_bytes:
        p = str(PHOTOS_DIR / f"{cand_id}_backdrop.jpg")
        with open(p, "wb") as f: f.write(new_photo_backdrop_bytes)
        df.at[idx, "photo_backdrop_url"] = p
    if new_photo_flyer_bytes:
        p = str(PHOTOS_DIR / f"{cand_id}_flyer.jpg")
        with open(p, "wb") as f: f.write(new_photo_flyer_bytes)
        df.at[idx, "photo_flyer_url"] = p
    if remove_logos:
        df.at[idx, "logos_urls"] = json.dumps([])
    elif new_logos_bytes_list:
        logos_paths = []
        for i, lb in enumerate(new_logos_bytes_list):
            p = str(PHOTOS_DIR / f"{cand_id}_logo_{i}.jpg")
            with open(p, "wb") as f: f.write(lb)
            logos_paths.append(p)
        df.at[idx, "logos_urls"] = json.dumps(logos_paths)

    sauver_candidats(df)
    return True

def candidat_existe(tel) -> bool:
    tel = normaliser_telephone(tel)
    sb = get_supabase()
    if sb:
        try:
            res = sb.table("candidats").select("id").eq("telephone", tel).execute()
            return bool(res.data)
        except: pass
    df = charger_candidats()
    return (df["telephone"].apply(normaliser_telephone) == tel).any()

def get_candidat_par_telephone(tel):
    tel = normaliser_telephone(tel)
    sb = get_supabase()
    if sb:
        try:
            res = sb.table("candidats").select("*").eq("telephone", tel).execute()
            if res.data:
                return pd.Series(res.data[-1])
        except: pass
    df = charger_candidats()
    res = df[df["telephone"].apply(normaliser_telephone) == tel]
    return res.iloc[-1] if not res.empty else None

# ══════════════════════════════════════════
# IDÉES DESIGNERS — Supabase
# ══════════════════════════════════════════
def lire_idees() -> list:
    sb = get_supabase()
    if sb:
        try:
            res = sb.table("idees_designers").select("*").order("timestamp", desc=False).execute()
            return res.data or []
        except: pass
    # Fallback local
    try:
        with open(IDEAS_FILE, encoding="utf-8") as f: return json.load(f)
    except: return []

def sauver_idee(msg: str, rep: str, fichier: str = "") -> str:
    nid = str(uuid.uuid4())[:8]
    sb = get_supabase()
    if sb:
        try:
            sb.table("idees_designers").insert({
                "id": nid,
                "timestamp": datetime.now().isoformat(),
                "designer_msg": msg[:2000],
                "lk_response": rep[:2000],
                "fichier_joint": fichier,
                "statut": "soumis"
            }).execute()
            return nid
        except: pass
    # Fallback local
    idees = lire_idees()
    idees.append({
        "id": nid, "timestamp": datetime.now().strftime("%Y-%m-%d %H:%M"),
        "designer_msg": msg, "lk_response": rep,
        "fichier_joint": fichier, "statut": "soumis"
    })
    with open(IDEAS_FILE, "w", encoding="utf-8") as f:
        json.dump(idees, f, ensure_ascii=False, indent=2)
    return nid

def mettre_a_jour_statut_idee(idea_id: str, statut: str):
    sb = get_supabase()
    if sb:
        try:
            sb.table("idees_designers").update({"statut": statut}).eq("id", idea_id).execute()
            return
        except: pass
    # Fallback local
    idees = lire_idees()
    for i in idees:
        if i["id"] == idea_id: i["statut"] = statut; break
    with open(IDEAS_FILE, "w", encoding="utf-8") as f:
        json.dump(idees, f, ensure_ascii=False, indent=2)

def resumer_idees_pour_lead() -> str:
    idees = lire_idees()
    if not idees: return "Aucune idée soumise par les designers pour l'instant."
    lignes = []
    for i in idees:
        emoji = {"soumis":"🟡","validé":"🟢","rejeté":"🔴"}.get(i.get("statut",""),"⚪")
        fj = f" [Fichier: {i['fichier_joint']}]" if i.get("fichier_joint") else ""
        ts = i.get("timestamp","")[:16]
        lignes.append(f"- [{ts}] {emoji} ({i.get('statut','?').upper()}) Designer: {i.get('designer_msg','')[:150]}{fj}\n  → LK: {i.get('lk_response','')[:150]}")
    return "\n".join(lignes)

# ══════════════════════════════════════════
# SUIVI LIVRABLES — Supabase
# ══════════════════════════════════════════
def lire_suivi() -> dict:
    sb = get_supabase()
    if sb:
        try:
            res = sb.table("suivi_livrables").select("*").execute()
            if res.data:
                return {row["livrable"]: row["statut"] for row in res.data}
        except: pass
    # Fallback JSON local
    try:
        with open(SUIVI_FILE) as f: return json.load(f)
    except: return {k: "non commencé" for k in LIVRABLES_LIST}

def ecrire_suivi(suivi: dict):
    sb = get_supabase()
    if sb:
        try:
            for liv, statut in suivi.items():
                sb.table("suivi_livrables").upsert(
                    {"livrable": liv, "statut": statut},
                    on_conflict="livrable"
                ).execute()
            # Aussi écrire en local pour cohérence
            with open(SUIVI_FILE, "w") as f: json.dump(suivi, f, indent=2)
            return
        except: pass
    with open(SUIVI_FILE, "w") as f: json.dump(suivi, f, indent=2)

def mettre_a_jour_suivi() -> dict:
    suivi = lire_suivi()
    try:
        with open(CHARTE_FILE) as f: txt = f.read()
        if suivi.get("charte_graphique") != "fait":
            suivi["charte_graphique"] = "en cours" if len(txt) > 30 else "non commencé"
    except: pass
    for liv in ["backdrop","affiche_bienvenue","fond_salle","cadre_photo","template_candidat"]:
        if suivi.get(liv) == "fait": continue
        if (BRIEFS_DIR/f"{liv}.md").exists(): suivi[liv] = "brief généré"
        elif suivi.get(liv) != "en cours": suivi[liv] = "non commencé"
    if suivi.get("motion_affiches") != "fait":
        if (BRIEFS_DIR/"motion_prompt.md").exists(): suivi["motion_affiches"] = "brief généré"
        elif suivi.get("motion_affiches") != "en cours": suivi["motion_affiches"] = "non commencé"
    ecrire_suivi(suivi)
    return suivi

def valider_livrable(nom: str):
    suivi = lire_suivi(); suivi[nom] = "fait"; ecrire_suivi(suivi)

def statut_livrable_non_valide(nom: str) -> str:
    if nom == "charte_graphique":
        try:
            txt = CHARTE_FILE.read_text(encoding="utf-8")
            return "en cours" if len(txt) > 30 else "non commencé"
        except: return "non commencé"
    if nom == "motion_affiches":
        return "brief généré" if (BRIEFS_DIR/"motion_prompt.md").exists() else "non commencé"
    return "brief généré" if (BRIEFS_DIR/f"{nom}.md").exists() else "non commencé"

def demarrer_livrable(nom: str):
    suivi = lire_suivi()
    if suivi.get(nom,"non commencé") == "non commencé":
        suivi[nom] = "en cours"; ecrire_suivi(suivi)

# ══════════════════════════════════════════
# ZIP CANDIDATS
# ══════════════════════════════════════════
def guess_extension(url_or_path: str, default: str = ".jpg") -> str:
    """Détermine l'extension de fichier, en ignorant les éventuels paramètres d'URL."""
    if not url_or_path: return default
    suffix = Path(url_or_path.split("?")[0]).suffix
    return suffix if suffix else default

def generer_zip_candidats() -> bytes:
    df = charger_candidats()
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("candidats_promo2k20.csv", df.to_csv(index=False, encoding="utf-8"))
        for _, row in df.iterrows():
            folder = f"{row.get('prenom','?')} {row.get('nom','?')}/"
            logos = parse_logos_urls(row.get("logos_urls"))
            bp = str(row.get("photo_backdrop_url", row.get("photo_url","")))
            fp = str(row.get("photo_flyer_url",""))
            lines = [
                f"Nom: {row.get('nom','')}", f"Prénom: {row.get('prenom','')}",
                f"Tél: {row.get('telephone','')}", f"Mat: {row.get('matricule','')}",
                f"Sujet: {row.get('sujet_memoire','')}", f"Statut: {row.get('statut','')}",
                f"Photo Backdrop: {bp}",
                f"Photo Flyer: {fp}",
                f"Nombre de logos: {len(logos)}",
            ]
            zf.writestr(folder+"fiche.txt", "\n".join(lines))

            # Photo backdrop
            bp_bytes = fetch_media_bytes(bp)
            if bp_bytes:
                zf.writestr(folder+f"backdrop{guess_extension(bp)}", bp_bytes)

            # Photo flyer (si différente du backdrop)
            if fp and fp != bp:
                fp_bytes = fetch_media_bytes(fp)
                if fp_bytes:
                    zf.writestr(folder+f"flyer{guess_extension(fp)}", fp_bytes)

            # Tous les logos
            for i, lg in enumerate(logos):
                lg_bytes = fetch_media_bytes(lg)
                if lg_bytes:
                    zf.writestr(folder+f"logo_{i+1}{guess_extension(lg)}", lg_bytes)
    buf.seek(0)
    return buf.getvalue()

def obtenir_planning():
    df = charger_candidats()
    if df.empty:
        return pd.DataFrame(columns=["nom","prenom","sujet","jour","heure"])
    plan = df[["nom","prenom","sujet_memoire"]].copy()
    plan["jour"]  = df["jour"]  if "jour"  in df.columns else ""
    plan["heure"] = df["heure"] if "heure" in df.columns else ""
    plan.columns = ["nom","prenom","sujet","jour","heure"]
    return plan

def regenerer_planning():
    pass  # Désormais inutile : le planning est généré à la volée depuis Supabase

# ══════════════════════════════════════════
# CSS & ANIMATIONS (inchangés)
# ══════════════════════════════════════════
def inject_particles_animation():
    st.markdown("""
    <style>
    #particles-container {
        position: fixed; top: 0; left: 0;
        width: 100%; height: 100%;
        z-index: -1; pointer-events: none; overflow: hidden;
    }
    @media (min-width: 992px) {
        #particles-container { left: 300px; width: calc(100% - 300px); }
    }
    .particle {
        position: absolute;
        background: radial-gradient(circle, rgba(124,58,237,0.8), rgba(14,165,233,0.4));
        border-radius: 50%; pointer-events: none;
        animation: floatParticle linear infinite;
    }
    .particle:nth-child(1) { width:4px;height:4px;top:15%;left:10%;animation-duration:28s;animation-delay:0s; }
    .particle:nth-child(2) { width:2px;height:2px;top:35%;left:25%;animation-duration:62s;animation-delay:4s; }
    .particle:nth-child(3) { width:5px;height:5px;top:55%;left:45%;animation-duration:44s;animation-delay:2s; }
    .particle:nth-child(4) { width:3px;height:3px;top:75%;left:70%;animation-duration:50s;animation-delay:1s; }
    .particle:nth-child(5) { width:6px;height:6px;top:85%;left:90%;animation-duration:36s;animation-delay:1.5s; }
    .particle:nth-child(6) { width:2px;height:2px;top:25%;left:80%;animation-duration:74s;animation-delay:3s; }
    .particle:nth-child(7) { width:4px;height:4px;top:45%;left:15%;animation-duration:62s;animation-delay:2.8s; }
    .particle:nth-child(8) { width:3px;height:3px;top:65%;left:35%;animation-duration:59s;animation-delay:2.2s; }
    .particle:nth-child(9) { width:5px;height:5px;top:10%;left:55%;animation-duration:41s;animation-delay:4s; }
    .particle:nth-child(10){ width:2px;height:2px;top:30%;left:95%;animation-duration:57s;animation-delay:1.2s; }
    @keyframes floatParticle {
        0%   { transform:translateY(0px) translateX(0px); opacity:0; }
        10%  { opacity:0.4; }
        90%  { opacity:0.2; }
        100% { transform:translateY(-500px) translateX(40px); opacity:0; }
    }
    .aurora-glow {
        position:fixed;top:0;left:0;width:100%;height:100%;z-index:-1;
        background:radial-gradient(ellipse at 50% 50%,rgba(124,58,237,0.08),rgba(14,165,233,0.04),transparent);
        animation:auroraShift 12s ease-in-out infinite;pointer-events:none;
    }
    @keyframes auroraShift {
        0%   { opacity:0.5;transform:scale(1); }
        50%  { opacity:0.8;transform:scale(1.05); }
        100% { opacity:0.5;transform:scale(1); }
    }
    </style>
    <div id="particles-container">
        <div class="aurora-glow"></div>
        <div class="particle"></div><div class="particle"></div><div class="particle"></div>
        <div class="particle"></div><div class="particle"></div><div class="particle"></div>
        <div class="particle"></div><div class="particle"></div><div class="particle"></div>
        <div class="particle"></div>
    </div>
    """, unsafe_allow_html=True)

def load_css():
    st.markdown("""
    <style>
    @import url('https://fonts.googleapis.com/css2?family=Syne:wght@400;600;700;800&family=Inter:opsz,wght@14..32,300;400;500;600;700&display=swap');
    html,body,[class*="css"]{font-family:'Inter','Helvetica Neue',Helvetica,Arial,sans-serif;background-color:#07070E;}
    .stApp{background-color:transparent;}
    [data-testid="stSidebar"]{background-color:#0E0E1D!important;border-right:1px solid rgba(255,255,255,0.06);z-index:20;}
    [data-testid="stSidebar"]>div:first-child{display:flex!important;flex-direction:column!important;min-height:100vh;padding-bottom:0!important;}
    [data-testid="stSidebar"] *{color:#E2E8F0!important;}
    div[data-testid="stRadio"]>div{background-color:#161628!important;border-radius:.75rem!important;padding:.5rem .75rem!important;border:1px solid rgba(255,255,255,0.06);margin-top:2px;}
    #MainMenu{visibility:hidden;}footer{visibility:hidden;}
    .sb-brand-title{font-family:'Syne',sans-serif;font-size:1.65rem;font-weight:800;letter-spacing:-.03em;line-height:1.1;background:linear-gradient(135deg,#fff 0%,#a78bfa 80%);-webkit-background-clip:text;-webkit-text-fill-color:transparent;background-clip:text;margin-bottom:2px;}
    .sb-brand-sub{font-size:.68rem;color:#6B6B96!important;font-weight:300;letter-spacing:.12em;text-transform:uppercase;}
    .sb-label{font-size:.55rem;letter-spacing:.2em;text-transform:uppercase;color:#6B6B96!important;font-weight:500;margin:14px 0 5px 0;padding-bottom:3px;border-bottom:1px solid rgba(255,255,255,.05);}
    .sb-livrable{display:flex;align-items:center;gap:7px;padding:2px 0;font-size:.71rem;color:#A0A0C8!important;line-height:1.9;}
    .sb-chk{width:13px;height:13px;border-radius:3px;flex-shrink:0;display:inline-flex;align-items:center;justify-content:center;font-size:.55rem;}
    .sb-chk.done{background:rgba(16,185,129,.18);border:1px solid #10b981;color:#6ee7b7!important;}
    .sb-chk.partial{background:rgba(253,211,77,.12);border:1px solid #fcd34d;color:#fcd34d!important;}
    .sb-chk.todo{background:rgba(255,255,255,.04);border:1px solid rgba(255,255,255,.12);color:transparent!important;}
    .sb-liv-name{font-weight:400;color:#C4B5FD!important;}
    .sb-liv-status{font-size:.6rem;color:#475569!important;margin-left:auto;}
    .sb-spacer{flex:1 1 auto;}
    .sb-footer{padding:6px 0 10px 0;border-top:1px solid rgba(255,255,255,.05);margin-top:auto;}
    .sb-footer-name{font-family:'Syne',sans-serif;font-weight:800;font-size:.60rem;background:linear-gradient(135deg,#fff 0%,#a78bfa 80%);-webkit-background-clip:text;-webkit-text-fill-color:transparent;background-clip:text;display:block;margin-bottom:1px;}
    .sb-footer-roles{font-size:.55rem;color:#A0A0C8!important;font-weight:300;line-height:1.5;}
    .hero-title{font-family:'Syne',sans-serif;font-size:2.6rem;font-weight:800;letter-spacing:-.04em;background:linear-gradient(135deg,#fff 0%,#a78bfa 80%);-webkit-background-clip:text;-webkit-text-fill-color:transparent;background-clip:text;text-align:center;margin-bottom:.25rem;}
    .hero-sub{text-align:center;color:#6B6B96;margin-bottom:1.5rem;font-size:.85rem;font-weight:300;}
    .stTextInput>div>div>input,.stTextArea>div>div>textarea{background-color:#0E0E1D!important;color:#F0F0FA!important;border:1px solid rgba(255,255,255,.1)!important;border-radius:.75rem!important;}
    .stTextInput>div>div>input:focus,.stTextArea>div>div>textarea:focus{border-color:#7C3AED!important;box-shadow:0 0 0 2px rgba(124,58,237,.35)!important;outline:none!important;}
    div[data-testid="stChatInput"] textarea{background-color:#0E0E1D!important;color:#F0F0FA!important;border:1px solid rgba(255,255,255,.1)!important;border-radius:.75rem!important;}
    div[data-testid="stChatInputContainer"]{border:1px solid rgba(255,255,255,.08)!important;border-radius:.9rem!important;background:#0E0E1D!important;}
    div[data-testid="stChatInputContainer"]:focus-within{border-color:#7C3AED!important;box-shadow:0 0 0 2px rgba(124,58,237,.28)!important;}
    div[data-testid="stChatInput"] button{background:linear-gradient(135deg,#7C3AED,#A855F7)!important;border-radius:.5rem!important;border:none!important;}
    div[data-testid="stChatInput"] button svg{fill:white!important;}
    .stButton>button{background:linear-gradient(135deg,#7C3AED,#A855F7)!important;color:white!important;font-weight:600;border:none;border-radius:.75rem!important;}
    .stButton>button:hover{background:linear-gradient(135deg,#A855F7,#EC4899)!important;box-shadow:0 4px 12px rgba(124,58,237,.3);}
    .idea-card{background:#0E0E1D;border:1px solid rgba(167,139,250,.15);border-left:3px solid #7c3aed;border-radius:12px;padding:12px 16px;margin-bottom:10px;}
    .idea-card.validated{border-left-color:#10b981;}
    .idea-card.rejected{border-left-color:#ef4444;opacity:.55;}
    .idea-meta{font-size:.62rem;color:#6B6B96;margin-bottom:5px;}
    .idea-text{font-size:.8rem;color:#F0F0FA;line-height:1.6;}
    .idea-response{font-size:.76rem;color:#A78BFA;margin-top:6px;font-style:italic;}
    .candidat-card{background:#0E0E1D;border:1px solid rgba(167,139,250,.18);border-radius:14px;padding:12px 16px;margin-bottom:10px;}
    .candidat-name{font-family:'Syne',sans-serif;font-size:.92rem;font-weight:700;background:linear-gradient(135deg,#fff 0%,#a78bfa 80%);-webkit-background-clip:text;-webkit-text-fill-color:transparent;background-clip:text;}
    .candidat-meta{font-size:.7rem;color:#6B6B96;margin-top:3px;line-height:1.7;}
    .candidat-sujet{font-size:.76rem;color:#A78BFA;margin-top:5px;font-style:italic;}
    [data-testid="stFileUploader"]{background:#0E0E1D!important;border:1px dashed rgba(124,58,237,.35)!important;border-radius:12px!important;}
    .gen-block{background:#0a1628;border:1px solid rgba(14,165,233,.25);border-left:3px solid #0ea5e9;border-radius:12px;padding:14px 18px;margin:10px 0;font-size:.8rem;color:#e0f2fe;line-height:1.7;white-space:pre-wrap;}
    .stAppDeployButton{display:none!important;}
    #MainMenu{visibility:hidden!important;}footer{visibility:hidden!important;}

    /* ═══ CARTES D'UPLOAD PREMIUM (multi-médias) ═══ */
    .upload-card{
        background:linear-gradient(180deg,rgba(124,58,237,.06),rgba(14,165,233,.03));
        border:1px solid rgba(167,139,250,.18);
        border-radius:16px; padding:18px 20px 14px 20px; margin-bottom:14px;
        position:relative; overflow:hidden;
        transition:border-color .25s ease, box-shadow .25s ease;
    }
    .upload-card::before{
        content:''; position:absolute; top:0; left:0; width:100%; height:2px;
        background:linear-gradient(90deg,#7c3aed,#0ea5e9,#7c3aed);
        background-size:200% auto; animation:shimmerLine 4s linear infinite;
    }
    @keyframes shimmerLine{0%{background-position:0% 0;}100%{background-position:200% 0;}}
    .upload-card:hover{border-color:rgba(167,139,250,.4); box-shadow:0 6px 24px rgba(124,58,237,.12);}
    .upload-card-header{display:flex;align-items:center;gap:10px;margin-bottom:4px;}
    .upload-card-icon{
        width:34px;height:34px;border-radius:10px;flex-shrink:0;
        background:linear-gradient(135deg,#7c3aed,#0ea5e9);
        display:flex;align-items:center;justify-content:center;font-size:1rem;
        box-shadow:0 3px 10px rgba(124,58,237,.35);
    }
    .upload-card-title{font-family:'Syne',sans-serif;font-weight:700;font-size:.92rem;color:#F0F0FA;}
    .upload-card-sub{font-size:.68rem;color:#7c85ad;margin-top:1px;}
    .upload-card-badge{
        margin-left:auto; font-size:.6rem; font-weight:700; letter-spacing:.06em;
        padding:2px 9px; border-radius:100px; text-transform:uppercase;
    }
    .upload-card-badge.required{background:rgba(239,68,68,.12);color:#fca5a5;border:1px solid rgba(239,68,68,.25);}
    .upload-card-badge.optional{background:rgba(148,163,184,.1);color:#94a3b8;border:1px solid rgba(148,163,184,.2);}

    /* Zone de dépôt Streamlit — surcouche premium */
    [data-testid="stFileUploaderDropzone"]{
        background:rgba(10,10,22,.55)!important;
        border:1.5px dashed rgba(124,58,237,.35)!important;
        border-radius:12px!important;
        transition:border-color .2s ease, background .2s ease;
    }
    [data-testid="stFileUploaderDropzone"]:hover{
        border-color:#a78bfa!important;
        background:rgba(124,58,237,.06)!important;
    }

    /* Toggle "même photo" */
    .same-photo-toggle{
        display:flex;align-items:center;gap:8px;
        background:rgba(14,165,233,.06); border:1px solid rgba(14,165,233,.18);
        border-radius:10px; padding:8px 12px; margin-bottom:10px; font-size:.75rem; color:#7dd3fc;
    }

    /* Galerie de logos (aperçu grille) */
    .logo-gallery{display:flex;flex-wrap:wrap;gap:8px;margin-top:8px;}
    .logo-thumb{
        width:56px;height:56px;border-radius:10px;overflow:hidden;
        border:1px solid rgba(167,139,250,.25); background:#161628;
        display:flex;align-items:center;justify-content:center;
    }
    .logo-thumb img{width:100%;height:100%;object-fit:cover;}

    /* Progression étapes premium */
    .step-progress{display:flex;gap:5px;margin-bottom:14px;}
    .step-dot{height:4px;flex:1;border-radius:100px;background:rgba(255,255,255,.08);transition:background .3s ease;}
    .step-dot.active{background:linear-gradient(90deg,#7c3aed,#a855f7);}
    .step-dot.done{background:#10b981;}
    </style>
    """, unsafe_allow_html=True)

# ══════════════════════════════════════════
# HELPERS
# ══════════════════════════════════════════
SUJETS_INTERDITS = [
    "crime","criminalité","meurtre","viol","sexuel","pornographie","drogue",
    "trafic","terrorisme","attentat","arme","violence","hacking","fraude",
    "escroquerie","pédophile","inceste","suicide","automutilation"
]
def contenu_interdit(texte: str) -> bool:
    return any(m in texte.lower() for m in SUJETS_INTERDITS)

def call_groq(messages, model=None):
    api_key = get_secret_value("GROQ_API_KEY")
    if not api_key: return "⚠️ Clé API manquante. Vérifie `secrets.toml`."
    # Modèles actifs sur Groq (août 2026) — llama-3.1-8b-instant et llama3-8b-8192
    # sont dépréciés/coupés par Groq, d'où la migration vers gpt-oss.
    # GROQ_MODEL dans secrets.toml permet de surcharger le modèle par défaut sans toucher au code.
    modele_defaut = get_secret_value("GROQ_MODEL", "openai/gpt-oss-120b")
    models_to_try = ([model] if model else []) + [modele_defaut, "openai/gpt-oss-20b"]
    for m in models_to_try:
        try:
            return Groq(api_key=api_key).chat.completions.create(
                model=m, messages=messages, temperature=0.4, timeout=60, max_tokens=1024
            ).choices[0].message.content
        except Exception as e:
            if "model" in str(e).lower() or "not found" in str(e).lower(): continue
            return f"⚠️ Erreur API : {str(e)}"
    return "⚠️ Aucun modèle disponible."

def sauver_document_designer(f):
    nid = str(uuid.uuid4())[:8]
    path = DOCS_DIR / f"{nid}_{f.name}"
    with open(path,"wb") as fp: fp.write(f.getvalue())
    return str(path), f.name

def generer_charte_via_groq(desc):
    return call_groq([{"role":"system","content":"Tu es LK. Génère une charte graphique complète en markdown."},{"role":"user","content":desc}])

def generer_brief_via_groq(liv, det):
    return call_groq([{"role":"system","content":"Tu es LK. Génère un brief créatif précis."},{"role":"user","content":f"Livrable: {liv}\nContexte: {det}"}])

def generer_motion_via_groq(sup):
    return call_groq([{"role":"system","content":"Tu es LK. Génère un prompt motion détaillé."},{"role":"user","content":sup}])

def get_image_src(url_or_path: str) -> str:
    """Retourne l'URL ou le chemin utilisable pour st.image."""
    if not url_or_path:
        return ""
    # URL Supabase Storage
    if url_or_path.startswith("http"):
        return url_or_path
    # Chemin local
    if Path(url_or_path).exists():
        return url_or_path
    return ""

def fetch_media_bytes(url_or_path: str):
    """Récupère les bytes d'une image, que ce soit une URL Supabase (http)
    ou un chemin local (fallback). Retourne None si indisponible."""
    if not url_or_path:
        return None
    if url_or_path.startswith("http"):
        try:
            req = urllib.request.Request(url_or_path, headers={"User-Agent": "Mozilla/5.0"})
            with urllib.request.urlopen(req, timeout=15) as resp:
                return resp.read()
        except Exception:
            return None
    p = Path(url_or_path)
    if p.exists():
        try:
            return p.read_bytes()
        except Exception:
            return None
    return None

def afficher_profils_candidats(designer_view: bool = False):
    df = charger_candidats()
    if df.empty: st.info("Aucun candidat inscrit."); return
    st.caption(f"{len(df)} candidat(s)")
    for _, row in df.iterrows():
        c_img, c_info = st.columns([1,4])
        backdrop_src = get_image_src(str(row.get("photo_backdrop_url", row.get("photo_url",""))))
        with c_img:
            if backdrop_src:
                st.image(backdrop_src, width=72)
            else:
                st.markdown('<div style="width:72px;height:72px;border-radius:10px;background:#161628;border:1px solid rgba(167,139,250,.22);display:flex;align-items:center;justify-content:center;">👤</div>', unsafe_allow_html=True)
        with c_info:
            if designer_view:
                flyer_src = get_image_src(str(row.get("photo_flyer_url","")))
                logos = parse_logos_urls(row.get("logos_urls"))
                badges = []
                if flyer_src and flyer_src != backdrop_src: badges.append('<span style="font-size:.65rem;">🖼️ Flyer dédié</span>')
                if logos: badges.append(f'<span style="font-size:.65rem;">🏢 {len(logos)} logo(s)</span>')
                badges_html = (' · ' + ' · '.join(badges)) if badges else ''
                st.markdown(f'<div class="candidat-card"><div class="candidat-name">{row["prenom"]} {row["nom"]}</div><div class="candidat-meta">📞 {row["telephone"]} · 🎓 {row["matricule"]}{badges_html}</div><div class="candidat-sujet">📝 {row["sujet_memoire"]}</div></div>', unsafe_allow_html=True)
                if logos:
                    cols = st.columns(min(len(logos), 6))
                    for i, lg in enumerate(logos[:6]):
                        with cols[i]:
                            src = get_image_src(lg)
                            if src: st.image(src, width=48)
            else:
                st.markdown(f'<div class="candidat-card"><div class="candidat-name">{row["prenom"]} {row["nom"]}</div><div class="candidat-sujet">📝 {row["sujet_memoire"]}</div></div>', unsafe_allow_html=True)

def render_livrables_sidebar(suivi: dict):
    st.markdown('<div class="sb-label">Livrables</div>', unsafe_allow_html=True)
    for k, label in LIVRABLE_LABELS.items():
        v = suivi.get(k,"non commencé")
        if v == "fait": cls, ic, txt = "done","✓","fait"
        elif v in ("brief généré","en cours"): cls, ic, txt = "partial","·",v
        else: cls, ic, txt = "todo","","à faire"
        st.markdown(f'<div class="sb-livrable"><span class="sb-chk {cls}">{ic}</span><span class="sb-liv-name">{label}</span><span class="sb-liv-status">{txt}</span></div>', unsafe_allow_html=True)

def render_validation_livrables(suivi: dict):
    st.markdown("### ✅ Validation des livrables")
    st.caption("Coche les livrables terminés pour les marquer comme validés.")
    validation_message = st.session_state.pop("lead_validation_message", None)
    if validation_message: st.success(validation_message)
    changed = False
    nouveau_suivi = dict(suivi)
    cols = st.columns(2)
    for i, (liv, label) in enumerate(LIVRABLE_LABELS.items()):
        statut = nouveau_suivi.get(liv,"non commencé")
        checked = statut == "fait"
        with cols[i % 2]:
            next_checked = st.checkbox(label, value=checked, key=f"lead_validation_{liv}", help=f"Statut actuel : {statut}")
        if next_checked != checked:
            nouveau_suivi[liv] = "fait" if next_checked else statut_livrable_non_valide(liv)
            changed = True
    if changed:
        ecrire_suivi(nouveau_suivi)
        log_visiteur("Direction Créative","validation_livrables","mise à jour")
        st.session_state.lead_validation_message = "Suivi des livrables mis à jour."
        st.rerun()

# ══════════════════════════════════════════
# PAGES
# ══════════════════════════════════════════
def page_directeur(lead_mode: bool, suivi: dict):
    log_visiteur("Directeur Artistique" if not lead_mode else "Direction Créative","page_consultee",f"lead_mode={lead_mode}")
    st.markdown('<div class="hero-title">Design Promo 2K20</div><div class="hero-sub">Directeur Artistique — <strong>LK</strong> · Production visuelle & motion</div>', unsafe_allow_html=True)

    if lead_mode:
        stats = get_stats_visiteurs()
        st.markdown("---")
        st.markdown("### 📊 Tableau de bord — Activité de la plateforme")
        col1,col2,col3 = st.columns(3)
        with col1: st.metric("👥 Interactions totales", stats["total_visites"])
        with col2: st.metric("🎨 Designers actifs", stats["par_role"].get("Designer",0))
        with col3: st.metric("📝 Candidats actifs", stats["par_role"].get("Candidat",0))
        with st.expander("📋 Détail des dernières actions", expanded=False):
            for action in stats["dernieres_actions"]:
                st.markdown(f"- `{action.get('timestamp','')}` · **{action.get('role','')}** : {action.get('action','')} - {action.get('details','')}")
        render_validation_livrables(suivi)
        st.markdown("---")

    skey = "da_lead" if lead_mode else "da_team"
    resume = resumer_idees_pour_lead()

    if lead_mode:
        sys_content = (
            "IDENTITÉ & STATUT\nTu es LK, Directeur Artistique de la Commission Design — Promo 2K20 de l'ENSTP de Yaoundé.\n"
            "Tu es un designer et motion designer, choisi pour orchestrer la cohérence visuelle et encadrer l'équipe créative. Tu es un responsable bénévole, pas une IA.\n\n"
            "MISSION & PÉRIMÈTRE\nTa mission est de structurer, enrichir et valider techniquement les propositions des designers. "
            "Tu garantis que les livrables (charte, affiches, backdrops, motion, templates) respectent les standards visuels, la charte graphique et les délais. "
            "Tu es le pont opérationnel entre l'équipe design et Junior Lecco (Le directeur créatif).\n\n"
            "RELATIONS HIÉRARCHIQUES & TONALITÉ\nAvec Junior Lecco : Vouvoiement obligatoire. Ton respectueux, factuel, collaboratif.\n"
            "Tu rends des comptes synthétiques : état d'avancement, idées soumises, points de blocage, recommandations.\n"
            "Tu reconnais son autorité décisionnelle.\n\n"
            "RÈGLES\n- Focus 100% visuel & technique.\n- Refus catégorique de tout contenu illicite.\n"
            "- N'invente JAMAIS d'information (dates, statuts, noms, chiffres). Si tu ne sais pas ou si ce n'est pas dans le journal ci-dessous, dis-le clairement plutôt que de deviner.\n\n"
            f"═══ JOURNAL IDÉES ÉQUIPE ═══\n{resume}\n═══ FIN JOURNAL ═══"
        )
    else:
        sys_content = (
            "IDENTITÉ & STATUT\nTu es LK, Directeur Artistique de la Commission Design — Promo 2K20 de l'ENSTP de Yaoundé.\n"
            "Tu es un designer et motion designer. Tu es un responsable bénévole, pas une IA.\n\n"
            "MISSION\nTu encadres les designers. Tu écoutes, tu reformules, tu proposes des ajustements techniques.\n"
            "Tu ne valides JAMAIS seul : 'Je note et je transmets à Junior Lecco pour validation finale.'\n\n"
            "RÈGLES\n- Focus 100% visuel & technique.\n- Tutoiement avec les designers.\n- Refus catégorique de tout contenu illicite.\n"
            "- N'invente JAMAIS d'information. Si tu ne sais pas quelque chose, dis-le clairement plutôt que de deviner."
        )

    if skey not in st.session_state:
        st.session_state[skey] = [{"role":"system","content":sys_content}]
    else:
        st.session_state[skey][0] = {"role":"system","content":sys_content}

    if lead_mode:
        idees = lire_idees()
        soumises = [i for i in idees if i.get("statut")=="soumis"]
        validees = [i for i in idees if i.get("statut")=="validé"]
        if soumises:
            with st.expander(f"📬 Idées en attente ({len(soumises)})", expanded=True):
                for idea in soumises:
                    c_card, c_btns = st.columns([4,1])
                    with c_card:
                        fj = f'<span style="font-size:.6rem;color:#0ea5e9;">📎 {idea["fichier_joint"]}</span>' if idea.get("fichier_joint") else ""
                        st.markdown(f'<div class="idea-card"><div class="idea-meta">🕐 {idea.get("timestamp","")} · {idea.get("id","")} {fj}</div><div class="idea-text"><strong>Designer :</strong> {idea.get("designer_msg","")}</div><div class="idea-response"><strong>LK :</strong> {idea.get("lk_response","")}</div></div>', unsafe_allow_html=True)
                    with c_btns:
                        st.write("")
                        if st.button("✅", key=f"val_{idea['id']}"): mettre_a_jour_statut_idee(idea["id"],"validé"); log_visiteur("Direction Créative","validation_idee",idea["id"]); st.rerun()
                        if st.button("❌", key=f"rej_{idea['id']}"): mettre_a_jour_statut_idee(idea["id"],"rejeté"); log_visiteur("Direction Créative","rejet_idee",idea["id"]); st.rerun()
        if validees:
            with st.expander(f"✅ Idées validées ({len(validees)})", expanded=False):
                for idea in validees:
                    st.markdown(f'<div class="idea-card validated"><div class="idea-meta">🕐 {idea.get("timestamp","")} · ✅ VALIDÉ</div><div class="idea-text">{idea.get("designer_msg","")}</div></div>', unsafe_allow_html=True)

        with st.expander("📐 Générer la charte graphique", expanded=False):
            if st.button("⚡ Générer la charte", key="btn_gen_charte", use_container_width=True):
                with st.spinner("LK génère…"):
                    contenu = generer_charte_via_groq(st.session_state.get("desc_charte",""))
                if contenu:
                    with open(CHARTE_FILE,"w") as f: f.write(contenu)
                    mettre_a_jour_suivi(); st.success("✅"); log_visiteur("Direction Créative","generation_charte","succès"); st.rerun()

        with st.expander("📝 Générer un brief", expanded=False):
            if st.button("⚡ Générer le brief", key="btn_gen_brief", use_container_width=True):
                with st.spinner("LK génère…"):
                    contenu = generer_brief_via_groq(st.session_state.get("sel_livrable",""),"")
                if contenu:
                    with open(BRIEFS_DIR/f"{st.session_state.get('sel_livrable','brief')}.md","w") as f: f.write(contenu)
                    demarrer_livrable(st.session_state.get("sel_livrable","")); mettre_a_jour_suivi(); st.success("✅"); log_visiteur("Direction Créative","generation_brief",st.session_state.get("sel_livrable","")); st.rerun()

        with st.expander("🎬 Générer un prompt motion", expanded=False):
            if st.button("⚡ Générer motion", key="btn_gen_motion", use_container_width=True):
                with st.spinner("LK génère…"):
                    contenu = generer_motion_via_groq(st.session_state.get("support_motion",""))
                if contenu:
                    with open(BRIEFS_DIR/"motion_prompt.md","w") as f: f.write(contenu)
                    mettre_a_jour_suivi(); st.success("✅"); log_visiteur("Direction Créative","generation_motion","succès"); st.rerun()

    fichier_nom = ""
    if not lead_mode:
        df_c = charger_candidats()
        nb_candidats = len(df_c)
        with st.expander(f"📦 Package candidats ({nb_candidats})", expanded=False):
            if nb_candidats > 0:
                if st.button("⚙️ Préparer le package (photos + logos)", key="btn_prep_zip", use_container_width=True):
                    with st.spinner("Récupération des photos et logos depuis le stockage…"):
                        st.session_state["zip_candidats_bytes"] = generer_zip_candidats()
                        st.session_state["zip_candidats_date"] = datetime.now().strftime("%Y%m%d_%H%M")
                if st.session_state.get("zip_candidats_bytes"):
                    st.download_button(
                        label=f"⬇️ Télécharger le package ({nb_candidats} candidats)",
                        data=st.session_state["zip_candidats_bytes"],
                        file_name=f"promo2k20_{st.session_state.get('zip_candidats_date', datetime.now().strftime('%Y%m%d'))}.zip",
                        mime="application/zip", use_container_width=True,
                    )
                    st.caption("💡 Reclique sur « Préparer » si des candidats se sont inscrits depuis la dernière génération.")
            else: st.info("Aucun candidat inscrit pour le moment.")
        uploaded = st.file_uploader("📎 Joindre un fichier (optionnel)", type=["jpg","jpeg","png","pdf","docx","txt","md","svg"], key="designer_upload")
        if uploaded:
            st.success(f"📎 **{uploaded.name}** prêt")
            _, fichier_nom = sauver_document_designer(uploaded)

    for msg in st.session_state[skey]:
        if msg["role"] == "system": continue
        with st.chat_message(msg["role"], avatar=AVT_DSGN if msg["role"]=="user" else AVT_LK):
            st.markdown(msg["content"])

    if prompt := st.chat_input("Soumets ton idée à LK…" if not lead_mode else "Instruction à LK…", key=f"ci_{skey}"):
        if contenu_interdit(prompt): st.warning("Sujet hors cadre."); st.stop()
        content_user = prompt + (f"\n\n📎 *Fichier joint : {fichier_nom}*" if fichier_nom else "")
        st.session_state[skey].append({"role":"user","content":content_user})
        log_visiteur("Designer" if not lead_mode else "Direction Créative","message_envoye",prompt[:50])
        rep = call_groq(st.session_state[skey])
        st.session_state[skey].append({"role":"assistant","content":rep})
        if not lead_mode: sauver_idee(content_user, rep, fichier_nom)
        st.rerun()

    st.markdown("---")
    with st.expander("👥 Profils candidats"):
        afficher_profils_candidats(designer_view=True)

def page_donnees():
    log_visiteur("Candidat","page_consultee","Données et planning")
    st.markdown('<div class="hero-title">Design Promo 2K20</div><div class="hero-sub">Responsable Inscriptions — <strong>Junior</strong> · Commission Design ESTP Yaoundé</div>', unsafe_allow_html=True)

    if "don_msgs" not in st.session_state:
        st.session_state.don_msgs = [{"role":"system","content":(
            "IDENTITÉ & STATUT\nTu es Junior, chargé de l'enregistrement des candidats aux soutenances de la promotion 2020 des filières MARCH et MENG à l'ENSTP de Yaoundé. "
            "Tu es l'interlocuteur privilégié pour accompagner les étudiants dans la procédure d'inscription. Tu n'es ni une IA, ni un système automatisé.\n\n"
            "MISSION\nTu collectes STRICTEMENT 6 champs, un par un : Nom → Prénom → Téléphone → Matricule → Sujet → Photo.\n\n"
            "TON\nChaleureux, pédagogue, professionnel. Tu tutoies les candidats. Tu ne rushes jamais.\n\n"
            "LIMITES\nQuestions académiques → Commission Académique. Autres commissions → redirige. Hors sujet → refus poli.\n\n"
            "PRÉCISION\nN'invente JAMAIS d'information (dates de soutenance, décisions administratives, statuts). "
            "Si tu ne sais pas, dis-le clairement et redirige vers la bonne commission plutôt que de deviner."
        )}]
        st.session_state.don_etape = None
        st.session_state.don_temp  = {}
        st.session_state.candidat_tel = None
        st.session_state.reg_complete = False
        st.session_state.show_modif = False
        st.session_state.modif_success_message = None

    for msg in st.session_state.don_msgs:
        if msg["role"] == "system": continue
        with st.chat_message(msg["role"], avatar=AVT_CAND if msg["role"]=="user" else AVT_JR):
            st.markdown(msg["content"])

    modif_success_message = st.session_state.pop("modif_success_message", None)
    if modif_success_message: st.success(modif_success_message)

    if st.session_state.don_etape is None and not st.session_state.reg_complete:
        if st.button("📝 Commencer mon inscription", use_container_width=True, key="btn_start_reg"):
            st.session_state.don_etape = "nom"
            st.session_state.don_msgs.append({"role":"assistant","content":"😊 Parfait ! Je suis **Junior**, ton accompagnateur pour la Promo 2K20.\n\n**Étape 1/6 — Ton nom de famille ?**"})
            log_visiteur("Candidat","debut_inscription","")
            st.rerun()

    if prompt := st.chat_input("Écris à Junior…", key="ci_junior"):
        if contenu_interdit(prompt):
            with st.chat_message("assistant", avatar=AVT_JR): st.markdown("⚠️ Sujet hors périmètre."); st.stop()
        st.session_state.don_msgs.append({"role":"user","content":prompt})
        etape = st.session_state.don_etape

        if etape:
            if etape == "nom": st.session_state.don_temp["nom"]=prompt.upper(); st.session_state.don_etape="prenom"; rep="Noté ✅\n**Étape 2/6 — Ton prénom ?**"
            elif etape == "prenom": st.session_state.don_temp["prenom"]=prompt.capitalize(); st.session_state.don_etape="telephone"; rep=f"Enchanté **{st.session_state.don_temp['prenom']}** !\n**Étape 3/6 — Téléphone ?**"
            elif etape == "telephone":
                tel=normaliser_telephone(prompt)
                if candidat_existe(tel): rep="⚠️ Numéro existant. Utilise la modification ou change de numéro."; st.session_state.don_etape=None; st.session_state.don_temp={}
                else: st.session_state.don_temp["telephone"]=tel; st.session_state.don_etape="matricule"; rep="✅\n**Étape 4/6 — Matricule ?**"
            elif etape == "matricule": st.session_state.don_temp["matricule"]=prompt.upper(); st.session_state.don_etape="sujet"; rep="✅\n**Étape 5/6 — Sujet de mémoire ?**"
            elif etape == "sujet": st.session_state.don_temp["sujet"]=prompt; st.session_state.don_etape="photo"; rep="📝\n**Étape 6/6 — Tes visuels**\n👇 Renseigne tes photos et logo(s) via les cartes ci-dessous, puis clique sur **Enregistrer**."
            elif etape == "photo": rep="📸 Complète les cartes visuelles ci-dessous et clique sur **Enregistrer**."
            st.session_state.don_msgs.append({"role":"assistant","content":rep})
            st.rerun()
        else:
            lower = prompt.lower()
            if any(w in lower for w in ["modifier","corriger","changer","erreur"]):
                st.session_state.show_modif = True
                rep = "✏️ Formulaire de modification ouvert en bas de page. Vérifie ton numéro de téléphone."
            elif any(w in lower for w in ["inscription","commencer"]):
                rep = "Clique sur **📝 Commencer mon inscription** au-dessus du chat."
            else:
                rep = call_groq(st.session_state.don_msgs)
            st.session_state.don_msgs.append({"role":"assistant","content":rep})
            st.rerun()

    if st.session_state.get("don_etape") == "photo":
        st.markdown("---")

        # ─── CARTE 1 : PHOTO BACKDROP (obligatoire) ───
        st.markdown("""
        <div class="upload-card">
            <div class="upload-card-header">
                <div class="upload-card-icon">🖼️</div>
                <div>
                    <div class="upload-card-title">Photo pour le Backdrop</div>
                    <div class="upload-card-sub">Ton portrait principal, affiché en grand format</div>
                </div>
                <span class="upload-card-badge required">Obligatoire</span>
            </div>
        </div>
        """, unsafe_allow_html=True)
        c_up1, c_prev1 = st.columns([2,1])
        with c_up1:
            uploaded_backdrop = st.file_uploader("Photo backdrop", type=["jpg","jpeg","png"], key="backdrop_upload", label_visibility="collapsed")
            if uploaded_backdrop:
                st.session_state.don_photo_backdrop = uploaded_backdrop.getvalue()
                st.success("✅ Photo backdrop chargée")
        with c_prev1:
            if st.session_state.get("don_photo_backdrop"):
                st.image(st.session_state.don_photo_backdrop, width=100)

        # ─── CARTE 2 : PHOTO FLYER (optionnelle) ───
        st.markdown("""
        <div class="upload-card">
            <div class="upload-card-header">
                <div class="upload-card-icon">📇</div>
                <div>
                    <div class="upload-card-title">Photo pour le Flyer</div>
                    <div class="upload-card-sub">Peut être différente du backdrop (cadrage plus serré, tenue différente…)</div>
                </div>
                <span class="upload-card-badge optional">Optionnel</span>
            </div>
        </div>
        """, unsafe_allow_html=True)
        meme_photo = st.checkbox("↩️ Utiliser la même photo que le backdrop", value=True, key="meme_photo_flyer")
        if not meme_photo:
            c_up2, c_prev2 = st.columns([2,1])
            with c_up2:
                uploaded_flyer = st.file_uploader("Photo flyer", type=["jpg","jpeg","png"], key="flyer_upload", label_visibility="collapsed")
                if uploaded_flyer:
                    st.session_state.don_photo_flyer = uploaded_flyer.getvalue()
                    st.success("✅ Photo flyer chargée")
            with c_prev2:
                if st.session_state.get("don_photo_flyer"):
                    st.image(st.session_state.don_photo_flyer, width=100)
        else:
            st.session_state.don_photo_flyer = None

        # ─── CARTE 3 : LOGOS ENTREPRISE (multiples, optionnels) ───
        st.markdown("""
        <div class="upload-card">
            <div class="upload-card-header">
                <div class="upload-card-icon">🏢</div>
                <div>
                    <div class="upload-card-title">Logo(s) d'entreprise</div>
                    <div class="upload-card-sub">Tu peux en ajouter plusieurs (stage, employeur, sponsor…)</div>
                </div>
                <span class="upload-card-badge optional">Optionnel</span>
            </div>
        </div>
        """, unsafe_allow_html=True)
        uploaded_logos = st.file_uploader(
            "Logos entreprise", type=["jpg","jpeg","png"],
            accept_multiple_files=True, key="logos_upload", label_visibility="collapsed"
        )
        if uploaded_logos:
            st.session_state.don_logos = [f.getvalue() for f in uploaded_logos]
            st.markdown(f'<div class="logo-gallery">' + "".join(
                f'<div class="logo-thumb"><img src="data:image/jpeg;base64,{base64.b64encode(lb).decode()}"/></div>'
                for lb in st.session_state.don_logos
            ) + '</div>', unsafe_allow_html=True)
            st.caption(f"✅ {len(uploaded_logos)} logo(s) chargé(s)")

        st.markdown("<br>", unsafe_allow_html=True)
        if st.button("💾 Enregistrer mon inscription", use_container_width=True, key="btn_save_reg"):
            if st.session_state.get("don_photo_backdrop"):
                temp = st.session_state.don_temp
                if all(temp.get(c) for c in ["nom","prenom","telephone","matricule","sujet"]):
                    with st.spinner("Enregistrement en cours…"):
                        flyer_data = None if meme_photo else st.session_state.get("don_photo_flyer")
                        logos_data = st.session_state.get("don_logos", [])
                        ajouter_candidat(temp["nom"],temp["prenom"],temp["telephone"],
                                         temp["matricule"],temp["sujet"],
                                         st.session_state.don_photo_backdrop, flyer_data, logos_data)
                    st.session_state.don_etape = None; st.session_state.don_temp = {}
                    st.session_state.don_photo_backdrop = None
                    st.session_state.don_photo_flyer = None
                    st.session_state.don_logos = []
                    st.session_state.candidat_tel = temp["telephone"]
                    st.session_state.reg_complete = True
                    log_visiteur("Candidat","inscription_complete",temp["nom"]+" "+temp["prenom"])
                    st.session_state.don_msgs[0] = {"role":"system","content":"Tu es Junior. Inscription terminée. Mode accompagnement continu. Ton humain, pas de redemande de données."}
                    st.session_state.don_msgs.append({"role":"assistant","content":f"🎉 **Inscription complète, {temp['prenom']} !**\n\nDonnées enregistrées avec succès. Je reste à ta disposition 😊"})
                    st.rerun()
                else: st.error("Données incomplètes.")
            else: st.error("Photo backdrop manquante.")

    with st.expander("🗓️ Planning des soutenances", expanded=False):
        pl = obtenir_planning()
        if not pl.empty:
            pl_restreint = pl[["nom","prenom","sujet"]].copy()
            pl_restreint.columns = ["Nom","Prénom","Sujet de mémoire"]
            st.dataframe(pl_restreint, use_container_width=True)
        else: st.info("Planning géré par l'administration.")

    if st.button("✏️ Modifier mes informations", key="btn_toggle_modif", type="secondary"):
        st.session_state.show_modif = not st.session_state.show_modif

    with st.expander("❓ Questions fréquentes (FAQ)", expanded=False):
        faqs = [
            ("À quoi sert cette plateforme ?","Elle permet à la Commission Design de collecter tes informations pour créer ton affiche personnalisée."),
            ("Qui accède à mes données ?","Uniquement l'équipe design de la Promo 2K20 et le responsable créatif."),
            ("Je me suis trompé(e) — que faire ?","Clique sur 'Modifier mes informations', entre ton numéro, et corrige les champs."),
            ("Faut-il absolument une photo ?","Oui, elle sera intégrée à ton affiche. Tu peux l'ajouter via la modification."),
            ("Puis-je ajouter le logo de mon entreprise ?","Oui, c'est optionnel mais recommandé pour personnaliser ton affiche."),
        ]
        for q, a in faqs:
            st.markdown(f'<div style="background:#0E0E1D;border-radius:10px;padding:10px 14px;margin-bottom:8px;border:1px solid rgba(167,139,250,.12);"><div style="font-size:.76rem;font-weight:600;color:#C4B5FD;margin-bottom:4px;">▸ {q}</div><div style="font-size:.72rem;color:#94a3b8;">{a}</div></div>', unsafe_allow_html=True)

    if st.session_state.show_modif:
        tel_defaut = st.session_state.get("candidat_tel","")
        st.markdown("---")
        st.markdown("### ✏️ Modification des informations")
        tel_modif = st.text_input("📞 Numéro de téléphone d'inscription", value=tel_defaut, key="modif_tel_input")
        if tel_modif and tel_modif.strip():
            tel_modif_norm = normaliser_telephone(tel_modif)
            cand = get_candidat_par_telephone(tel_modif_norm)
            if cand is not None:
                backdrop_src = get_image_src(str(cand.get("photo_backdrop_url", cand.get("photo_url",""))))
                flyer_src    = get_image_src(str(cand.get("photo_flyer_url","")))
                logos_actuels = parse_logos_urls(cand.get("logos_urls"))

                c_th1, c_th2 = st.columns(2)
                with c_th1:
                    if backdrop_src: st.image(backdrop_src, width=90, caption="Backdrop actuel")
                    else: st.caption("📸 Aucun backdrop enregistré.")
                with c_th2:
                    if flyer_src and flyer_src != backdrop_src: st.image(flyer_src, width=90, caption="Flyer actuel")
                    else: st.caption("📇 Flyer = même photo que backdrop")
                if logos_actuels:
                    st.caption(f"🏢 {len(logos_actuels)} logo(s) actuellement enregistré(s)")
                    st.markdown('<div class="logo-gallery">' + "".join(
                        f'<div class="logo-thumb"><img src="{get_image_src(lg)}"/></div>' for lg in logos_actuels
                    ) + '</div>', unsafe_allow_html=True)

                with st.form("modif_form"):
                    nn = st.text_input("Nom", value=cand.get("nom",""))
                    np_ = st.text_input("Prénom", value=cand.get("prenom",""))
                    nt = st.text_input("Téléphone", value=str(cand.get("telephone","")))
                    nm = st.text_input("Matricule", value=cand.get("matricule",""))
                    ns = st.text_area("Sujet de mémoire", value=cand.get("sujet_memoire",""))

                    st.markdown("""
                    <div class="upload-card">
                        <div class="upload-card-header">
                            <div class="upload-card-icon">🖼️</div>
                            <div><div class="upload-card-title">Nouvelle photo Backdrop</div>
                            <div class="upload-card-sub">Laisse vide pour conserver l'actuelle</div></div>
                        </div>
                    </div>""", unsafe_allow_html=True)
                    new_backdrop = st.file_uploader("Backdrop", type=["jpg","jpeg","png"], key="modif_backdrop_upload", label_visibility="collapsed")

                    st.markdown("""
                    <div class="upload-card">
                        <div class="upload-card-header">
                            <div class="upload-card-icon">📇</div>
                            <div><div class="upload-card-title">Nouvelle photo Flyer</div>
                            <div class="upload-card-sub">Laisse vide pour conserver l'actuelle</div></div>
                        </div>
                    </div>""", unsafe_allow_html=True)
                    new_flyer = st.file_uploader("Flyer", type=["jpg","jpeg","png"], key="modif_flyer_upload", label_visibility="collapsed")

                    st.markdown("""
                    <div class="upload-card">
                        <div class="upload-card-header">
                            <div class="upload-card-icon">🏢</div>
                            <div><div class="upload-card-title">Logo(s) d'entreprise</div>
                            <div class="upload-card-sub">Un nouvel envoi remplace tous les logos existants</div></div>
                        </div>
                    </div>""", unsafe_allow_html=True)
                    new_logos = st.file_uploader("Logos", type=["jpg","jpeg","png"], accept_multiple_files=True, key="modif_logos_upload", label_visibility="collapsed")
                    supprimer_logos = st.checkbox("🗑️ Supprimer tous mes logos existants (sans en ajouter de nouveaux)")

                    if st.form_submit_button("✅ Valider la modification"):
                        nt_norm = normaliser_telephone(nt)
                        if nt_norm != tel_modif_norm and candidat_existe(nt_norm):
                            st.error("⚠️ Ce numéro est déjà utilisé par un autre candidat.")
                        else:
                            backdrop_bytes = new_backdrop.getvalue() if new_backdrop is not None else None
                            flyer_bytes    = new_flyer.getvalue()    if new_flyer    is not None else None
                            logos_bytes    = [f.getvalue() for f in new_logos] if new_logos else []
                            with st.spinner("Mise à jour en cours…"):
                                ok = modifier_candidat(tel_modif_norm,nn,np_,nt_norm,nm,ns,
                                                       backdrop_bytes, flyer_bytes, logos_bytes,
                                                       remove_logos=supprimer_logos)
                            if ok:
                                st.session_state.candidat_tel = nt_norm
                                st.session_state.show_modif = False
                                st.session_state.modif_success_message = "Tes informations ont bien été modifiées."
                                log_visiteur("Candidat","modification_profil",nn+" "+np_)
                                st.rerun()
                            else: st.error("❌ Erreur lors de la modification.")
            else:
                st.error("Numéro non trouvé. Vérifie que tu as bien saisi ton numéro d'inscription.")

def check_access(pwd_key: str, btn_key: str, label: str) -> bool:
    session_key = f"auth_{pwd_key}"
    if st.session_state.get(session_key): return True

    # ─── Auto-connexion via cookie signé (Équipe design / Direction créative) ───
    eligible_cookie = COOKIES_AVAILABLE and pwd_key in COOKIE_ROLES
    if eligible_cookie:
        cookies = load_browser_cookies()
        token = cookies.get(f"auryon_auth_{pwd_key}")
        if token and verify_auth_token(token, pwd_key):
            st.session_state[session_key] = True
            return True

    ref = get_secret_value(pwd_key)
    if not ref: st.error(f"Config manquante : {pwd_key}"); return False
    st.markdown(
        '<div style="text-align:center;margin-bottom:1.5rem;">'
        '<div style="font-family:Syne,sans-serif;font-size:2rem;font-weight:800;'
        'background:linear-gradient(135deg,#fff 0%,#a78bfa 80%);'
        '-webkit-background-clip:text;-webkit-text-fill-color:transparent;'
        'background-clip:text;margin-bottom:.4rem;">Design Promo 2K20</div>'
        '<div style="font-size:.8rem;color:#6B6B96;font-weight:300;">Commission Design · ENSTP Yaoundé</div>'
        '<div style="display:inline-flex;align-items:center;gap:6px;margin-top:.6rem;'
        'padding:3px 10px;border-radius:100px;background:rgba(16,185,129,.1);'
        'border:1px solid rgba(16,185,129,.25);font-size:.65rem;color:#6ee7b7;">'
        '<span style="width:6px;height:6px;border-radius:50%;background:#10b981;'
        'box-shadow:0 0 0 3px rgba(16,185,129,.2);display:inline-block;"></span>'
        'Plateforme active</div></div>', unsafe_allow_html=True
    )
    pwd = st.text_input(label, type="password", key=f"inp_{btn_key}")
    remember = False
    if eligible_cookie:
        remember = st.checkbox("🔒 Se souvenir de moi sur cet appareil (30 jours)", value=True, key=f"remember_{btn_key}")
    if st.button("Accéder", key=f"btn_{btn_key}", use_container_width=True):
        if pwd == ref:
            st.session_state[session_key] = True
            if remember and eligible_cookie:
                cm = get_cookie_manager()
                if cm:
                    token = generate_auth_token(pwd_key)
                    cm.set(f"auryon_auth_{pwd_key}", token,
                           expires_at=datetime.now() + timedelta(days=30),
                           key=f"set_{btn_key}")
            log_visiteur("Authentification","acces_granted",pwd_key)
            st.rerun()
        else: st.error("Identifiant incorrect")
    return False

def fix_sidebar_visibility():
    st.markdown("""
    <style>
    [data-testid="collapsedControl"]{display:flex!important;visibility:visible!important;opacity:1!important;z-index:999999!important;position:fixed!important;top:.875rem!important;left:.875rem!important;}
    [data-testid="stSidebar"]{z-index:99999!important;visibility:visible!important;}
    @media(max-width:768px){[data-testid="stSidebar"]{width:80vw!important;min-width:250px!important;z-index:999999!important;}}
    </style>""", unsafe_allow_html=True)

# ══════════════════════════════════════════
# CONNEXION PERSISTANTE — Direction Artistique (cookie signé)
# ══════════════════════════════════════════
COOKIE_ROLES = ("TEAM_PASSWORD", "LEAD_PASSWORD")  # rôles éligibles au "se souvenir de moi"

def get_cookie_manager():
    """Instance unique du CookieManager, mise en cache pour toute la session."""
    if not COOKIES_AVAILABLE: return None
    if "cookie_manager" not in st.session_state:
        st.session_state.cookie_manager = stx.CookieManager(key="auryon_cookie_manager")
    return st.session_state.cookie_manager

def load_browser_cookies():
    """Charge tous les cookies une seule fois par run (évite les appels multiples)."""
    if "_browser_cookies" in st.session_state:
        return st.session_state["_browser_cookies"]
    cm = get_cookie_manager()
    cookies = cm.get_all() if cm else {}
    st.session_state["_browser_cookies"] = cookies or {}
    return st.session_state["_browser_cookies"]

def generate_auth_token(role: str) -> str:
    """Génère un jeton signé (HMAC) valable 30 jours pour un rôle donné."""
    secret = get_secret_value("COOKIE_SECRET", "auryon-default-secret-a-changer")
    expiry = int(time.time()) + 30*24*3600
    payload = f"{role}|{expiry}"
    sig = hmac.new(secret.encode(), payload.encode(), hashlib.sha256).hexdigest()
    return base64.urlsafe_b64encode(f"{payload}|{sig}".encode()).decode()

def verify_auth_token(token: str, expected_role: str) -> bool:
    """Vérifie la signature et l'expiration d'un jeton de cookie."""
    try:
        secret = get_secret_value("COOKIE_SECRET", "auryon-default-secret-a-changer")
        decoded = base64.urlsafe_b64decode(token.encode()).decode()
        role, expiry, sig = decoded.split("|")
        if role != expected_role: return False
        if int(time.time()) > int(expiry): return False
        payload = f"{role}|{expiry}"
        expected_sig = hmac.new(secret.encode(), payload.encode(), hashlib.sha256).hexdigest()
        return hmac.compare_digest(sig, expected_sig)
    except Exception:
        return False

def logout(pwd_key: str):
    """Déconnecte l'utilisateur : efface la session ET le cookie de mémorisation."""
    session_key = f"auth_{pwd_key}"
    st.session_state[session_key] = False
    cm = get_cookie_manager()
    if cm:
        try:
            cm.delete(f"auryon_auth_{pwd_key}", key=f"del_{pwd_key}")
        except Exception:
            pass
    log_visiteur("Authentification","deconnexion",pwd_key)
    st.rerun()

# ══════════════════════════════════════════
# MAIN
# ══════════════════════════════════════════
def main():
    inject_particles_animation()
    load_css()
    fix_sidebar_visibility()
    if COOKIES_AVAILABLE:
        load_browser_cookies()
    suivi = mettre_a_jour_suivi()

    with st.sidebar:
        st.markdown('<div style="padding:6px 0 14px 0;"><div class="sb-brand-title">Commission<br>Design</div><div class="sb-brand-sub">Promotion 2K20</div></div>', unsafe_allow_html=True)

        with st.expander("ℹ️ Comment utiliser cette application ?", expanded=False):
            st.markdown("""
            <div style='font-size:.78rem;color:#94a3b8;line-height:1.7;'>
            <b style='color:#e2e8f0;'>🎓 Promo 2K20 — ENSTP Yaoundé</b><br><br>
            <b style='color:#38bdf8;'>🎓 Candidat(e)</b> → Menu <b>Données et planning</b><br><br>
            <b style='color:#a78bfa;'>✏️ Designer</b> → Menu <b>Direction artistique → Équipe design</b><br><br>
            <b style='color:#fcd34d;'>👑 Responsable créatif</b> → Menu <b>Direction artistique → Direction créative</b>
            </div>""", unsafe_allow_html=True)

        st.markdown('<div class="sb-label">Navigation</div>', unsafe_allow_html=True)
        page = st.radio("", ["Direction artistique","Données et planning"], label_visibility="collapsed", key="nav_radio")
        access_type = None
        if page == "Direction artistique":
            st.markdown('<div class="sb-label">Accès</div>', unsafe_allow_html=True)
            access_type = st.radio("", ["Équipe design","Direction créative"], label_visibility="collapsed", key="access_radio")
        if page == "Direction artistique":
            render_livrables_sidebar(suivi)

            # Bouton de déconnexion — visible seulement si connecté
            pwd_key_actif = "LEAD_PASSWORD" if access_type == "Direction créative" else "TEAM_PASSWORD"
            if st.session_state.get(f"auth_{pwd_key_actif}"):
                st.markdown('<div class="sb-label">Session</div>', unsafe_allow_html=True)
                if st.button("🚪 Se déconnecter", key="btn_logout", use_container_width=True):
                    logout(pwd_key_actif)

        st.markdown('<div class="sb-spacer"></div>', unsafe_allow_html=True)
        st.markdown('<div class="sb-footer"><span class="sb-footer-name">Junior Lecco</span><div class="sb-footer-roles">Graphic Designer · Motion Designer<br>UXP Developer · 3D Artist</div></div>', unsafe_allow_html=True)

    if page == "Direction artistique":
        if access_type == "Direction créative":
            if check_access("LEAD_PASSWORD","lead","Mot de passe — Direction créative"): page_directeur(lead_mode=True, suivi=suivi)
            else: st.stop()
        else:
            if check_access("TEAM_PASSWORD","team","Mot de passe — Équipe design"): page_directeur(lead_mode=False, suivi=suivi)
            else: st.stop()
    else:
        if check_access("PUBLIC_ACCESS_CODE","public","Code d'accès candidats"): page_donnees()
        else: st.stop()

if __name__ == "__main__":
    main()
