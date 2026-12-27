# QueueWatch

Projet sous licence MIT. Un premier adaptateur local en lecture seule est disponible.

## Plan de travail

Stack : Python, Celery, Redis, RabbitMQ, FastAPI, React TypeScript.
Objectif : observabilité des workers et queues, profondeur, statistiques, échecs/retries, tâches programmées, heartbeats, latence, alertes, historique multi-environnements.
MVP : adaptateur local de monitoring, données de test synthétiques, liste workers/queues, tests. Lecture seule par défaut ; aucune purge, retry, annulation ou changement broker sans autorisation.

Critère de validation du MVP — Comparer les files et workers au jeu synthétique et vérifier zéro écriture.

## Vérification

uv run --isolated --no-project --python 3.12 python -m unittest test_setup.py

Ce contrôle vérifie uniquement les prérequis et la documentation. Lors du premier développement, verrouiller les dépendances et ajouter le test fonctionnel décrit ci-dessus.

## MVP local

L'API expose les instantanés en lecture seule via `GET /workers` et `GET /queues`.
Par défaut, les listes sont vides : aucune connexion à un broker n'est effectuée.
Pour fournir des données locales, construire un `LocalSnapshot` avec des objets
`Worker` et `Queue`, puis le transmettre à `create_app(snapshot)`. Les valeurs
sont des instantanés, pas des données Celery en temps réel.

```sh
uv sync --locked
uv run --locked uvicorn queuewatch.app:app --reload
PYTHONDONTWRITEBYTECODE=1 uv run --locked python -m unittest discover -v
```
