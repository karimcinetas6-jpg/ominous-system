# Plan d’installation et de déploiement crawl4ai Windows + GCP

## 1. Objectif et périmètre
- Mettre en place une application « Fetch URL Recherche Web » basée sur crawl4ai fonctionnant sur Windows 10/11.
- Déployer un backend GCP serverless (Cloud Run Jobs + Pub/Sub) pour lancer des agents de scraping parallèles à la demande.
- Fournir un processus d’installation Windows reproductible, léger et sans exécutable monolithique.

## 2. Synthèse des constats initiaux
- Workspace local actuellement vide : aucune structure de projet existante.
- Crawl4ai nécessite Python 3.10+, Playwright et dépendances C++ (Visual Studio Build Tools) pour Windows.
- L’approche exe est écartée au profit d’une intégration Python directe et de services gérés GCP.
- Architecture cible : orchestrateur Cloud Run, fan-out Pub/Sub, Cloud Run Jobs parallèles, stockage Cloud Storage + Cloud SQL.

## 3. Roadmap hiérarchique

### 3.1 Préparation environnement Windows 10/11
- Installer/actualiser :
  - Windows Subsystem for Linux 2 (optionnel mais recommandé pour Docker/Playwright).
  - Python 3.11 via installer officiel et configurer `py` launcher.
  - Visual Studio C++ Build Tools / Microsoft VC++ Redistributable.
  - Google Cloud SDK + CLI (`gcloud`, `gsutil`).
  - Playwright browsers (`playwright install --with-deps chromium`).
      - Alternative (plus fiable) : `python -m playwright install --with-deps chromium`.
- Créer environnement virtuel dédié :
  - `python -m venv %USERPROFILE%\crawl4ai-venv`.
  - Activer, mettre à jour `pip`, installer `crawl4ai`, `playwright`, `rich`, `typer`.
- Vérifier installation :
  - `crawl4ai-doctor` pour diagnostics.
  - Script de test simple avec `AsyncWebCrawler`.

### 3.2 Adaptation du module Fetch URL Recherche Web
- Structurer package Python :
  - Dossier `fetch_url_app/` avec modules `__init__.py`, `cli.py`, `config.py`, `services/`.
- Implémenter CLI/GUI légère :
  - Utiliser `typer` ou `click` + `rich` pour interface console.
  - Exposer commandes : `fetch run --url`, `fetch batch --file`.
- Gestion configuration :
  - Fichier `.env` (URL orchestrateur, clés API, paramètres Playwright).
  - Chargement via `python-dotenv` ou `pydantic-settings`.
- Implémenter client REST orchestrateur :
  - Session HTTP (`httpx`) avec retries, timeouts.
  - Sérialisation JSON (jobs Pub/Sub).
- Ajouter logging structuré :
  - `logging` + `rich`/`json` handlers.
  - Dossier `%APPDATA%\FetchURL\logs`.

### 3.3 Conteneurisation des agents crawl4ai
- Créer dossier `infra/agent/` avec :
  - `Dockerfile` basé sur `python:3.11-slim`.
  - `requirements.txt` (crawl4ai, google-cloud-pubsub, google-cloud-storage, google-cloud-sql-connector, httpx, uvloop si compatible).
  - Script `agent.py` :
    - Récupère message Pub/Sub (JSON url, options).
    - Exécute `AsyncWebCrawler`.
    - Stocke résultats (Cloud Storage, Cloud SQL).
    - Gestion erreurs/retry idempotents.
  - Tests unitaires de parsing message et stockage.
- Pipeline local WSL2 :
  - `docker build`, `docker run` avec variables d’env.
  - Mock Pub/Sub via message JSON.

### 3.4 Infrastructure Google Cloud Platform
- Vérifications préalables : quotas Cloud Run Jobs, Pub/Sub, Cloud Storage, Cloud SQL (2026).
- Activer APIs : Cloud Run, Cloud Build, Artifact Registry, Pub/Sub, Cloud SQL Admin, Secret Manager.
- Créer ressources :
  - Configuration Cloud Run Jobs :
      - Parallelism : 300 (max containers simultanés pour scraping)
          - Timeout par tâche : 600s (10 minutes par URL)
              - Ressources : 2 vCPU, 4 GiB RAM (requis pour Playwright/Chromium)
                  - Exécution asynchrone avec retry automatique (max 3 tentatives)
  - Pub/Sub : topic `scraper-topic`, subscription pull `scraper-agent-sub`, 
      - Dead Letter Queue : topic `scraper-dlq` pour messages en échec (après 5 tentatives)dead-letter optional.
  - Cloud Storage : bucket `scraper-results-<project>` (région alignée).
  - Cloud SQL PostgreSQL 15 : instance `scraper-db`, base `scraper`, user `scraper_user` (connexion via Cloud SQL Python Connector, pas de proxy requis).  - Secret Manager : stocker credentials DB, service accounts.
- Déployer orchestrateur :
  - Service Cloud Run (`scraper-orchestrator`) via `gcloud run deploy` ou Cloud Build.
  - Endpoint POST `/dispatch` recevant payload (liste URLs, options).
  - Publication Pub/Sub avec `PublisherClient`.
- Déployer Cloud Run Job agents :
  - `gcloud run jobs create scraper-agent --image ... --task-count N --parallelism N --set-secrets ...`.
  - Configurer `--max-retries`, `--timeout`, `--memory`, `--cpu`.
  - Planifier via Cloud Scheduler ou déclenchement manuel `gcloud run jobs execute`.
- Connexions Cloud SQL :
  - Utiliser connecteur officiel ou SQL proxy.
  - Créer tables (urls, résultats, metadata, logs).

### 3.5 Automatisation installation Windows
- Script PowerShell `install-fetch-url.ps1` :
  - Création/activation venv, installation requirements.
  - Téléchargement fichiers config modèles (`.env.example`).
  - Paramétrage variables env GCP (`GOOGLE_APPLICATION_CREDENTIALS`).
  - Tests finaux (`fetch doctor`).
- Emballer distribution :
  - Option 1 : ZIP avec script + docs.
  - Option 2 : MSI via WiX/Advanced Installer (raccourci bureau « Lancer Fetch URL »).
- Documentation utilisateur :
  - Guide PDF/MD (installation, configuration, utilisation, dépannages).

### 3.6 Observabilité, sécurité et gouvernance
- Logging & monitoring :
  - Cloud Logging dashboards (orchestrateur, agents).
  - Alertes quotas (Pub/Sub, Cloud Run), erreurs jobs.
  - Export vers BigQuery ou Cloud Storage pour audit.
- Sécurité :
  - IAM : service accounts dédiées (orchestrateur, agents, storage, SQL), principes du moindre privilège.
  - Rotation clés via Secret Manager + Workflows.
  - VPC connectors si ressources privées.
- Tests & validation :
  - Tests unitaires/integ côté Python.
  - Tests end-to-end (pipeline complet) sur projet GCP sandbox.
  - Scénarios de retry/failure (Pub/Sub dead-letter, job timeout).

## 4. Besoins externes et prérequis
- Project ID GCP : `project-91ffa63d-6bed-405c-bc3` (région : `europe-west1`).- Service accounts + clés JSON avec rôles :
  - **Compte de service existant** : `app-ia-backend@project-91ffa63d-6bed-405c-bc3.iam.gserviceaccount.com`
    - **APIs déjà activées** : Cloud Run Admin, Vertex AI, Gemini for Google Cloud, Pub/Sub.
      - **APIs supplémentaires à activer** : Cloud SQL Admin, Cloud Storage, Artifact Registry, Cloud Build.
  - Pub/Sub Publisher/Sub.

  - **Commandes gcloud pour configuration** :
    ```bash
    # Configurer le projet par défaut
    gcloud config set project project-91ffa63d-6bed-405c-bc3

    # Activer les APIs nécessaires
    gcloud services enable sqladmin.googleapis.com storage.googleapis.com artifactregistry.googleapis.com cloudbuild.googleapis.com

    # Créer un topic Pub/Sub
    gcloud pubsub topics create scraper-topic --project=project-91ffa63d-6bed-405c-bc3

    # Créer une subscription Pub/Sub
    gcloud pubsub subscriptions create scraper-agent-sub \
      --topic=scraper-topic \
      --ack-deadline=600 \
      --max-retry-delay=60s

    # Créer un bucket Cloud Storage (nom concret)
    gsutil mb -p project-91ffa63d-6bed-405c-bc3 -c STANDARD -l europe-west1 gs://scraper-results-project-91ffa63d-6bed-405c-bc3/
    ```

  - **Variables d'environnement pour le code Python** :
    ```bash
    export PROJECT_ID="project-91ffa63d-6bed-405c-bc3"
    export REGION="europe-west1"
    export PUBSUB_TOPIC="scraper-topic"
    export PUBSUB_SUBSCRIPTION="scraper-agent-sub"
    export STORAGE_BUCKET="scraper-results-project-91ffa63d-6bed-405c-bc3"
    export CLOUD_SQL_CONNECTION_NAME="project-91ffa63d-6bed-405c-bc3:europe-west1:scraper-db"
    export SERVICE_ACCOUNT="app-ia-backend@project-91ffa63d-6bed-405c-bc3.iam.gserviceaccount.com"
    ```

  - **Exemple de code Python pour publier dans Pub/Sub** :
    ```python
    from google.cloud import pubsub_v1
    import json

    project_id = "project-91ffa63d-6bed-405c-bc3"
    topic_id = "scraper-topic"

    publisher = pubsub_v1.PublisherClient()
    topic_path = publisher.topic_path(project_id, topic_id)

    # Publier un message avec une URL à scraper
    message_data = {"url": "https://example.com", "depth": 1}
    future = publisher.publish(topic_path, json.dumps(message_data).encode("utf-8"))
    print(f"Published message ID: {future.result()}")
    ```
  - Cloud Run Admin / Invoker.
  - Cloud SQL Client.
  - Storage Admin.
- Identifiants base Cloud SQL (instance, DB, user, mot de passe).
- Confirmation des APIs déjà activées ou autorisation pour les activer.
- Décision sur UI utilisateur (CLI Rich vs mini GUI) et exigences branding.
- Liste initiale des sites/URLs à crawler et contraintes légales (robots.txt, fréquence).
- Politique de stockage/retention des données (durée, anonymisation, chiffrement).

## 5. Actions de suivi
- Collecter les informations GCP listées ci-dessus.
- Valider limites/quota actualisés (Cloud Run Jobs, Pub/Sub) via documentation 2026.
- Définir cible performance (Nb URLs, SLA, temps max de crawl).
- Prioriser livrables (prototype local, PoC GCP, packaging final) et calendrier.
- Planifier revues de code et sessions de test utilisateur sur Windows 10 et 11.

- Configurer monitoring et alertes :
  - Cloud Logging pour tracer exécutions et erreurs.
    - Cloud Monitoring : dashboards avec métriques (temps crawl, taux succès).
      - Budget Alerts : définir seuils (ex: 50€/mois) avec notifications email.