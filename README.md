# QueueWatch

Projet en préparation sous licence MIT. Le MVP reste à implémenter.

## Plan de travail

Stack : Python, Celery, Redis, RabbitMQ, FastAPI, React TypeScript.
Objectif : observabilité des workers et queues, profondeur, statistiques, échecs/retries, tâches programmées, heartbeats, latence, alertes, historique multi-environnements.
MVP : adaptateur local de monitoring, données de test synthétiques, liste workers/queues, tests. Lecture seule par défaut ; aucune purge, retry, annulation ou changement broker sans autorisation.

Critère de validation du MVP — Comparer les files et workers au jeu synthétique et vérifier zéro écriture.

## Vérification

uv run --isolated --no-project --python 3.12 python -m unittest test_setup.py

Ce contrôle vérifie uniquement les prérequis et la documentation. Lors du premier développement, verrouiller les dépendances et ajouter le test fonctionnel décrit ci-dessus.
