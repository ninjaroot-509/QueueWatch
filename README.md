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

Pour charger un instantané au démarrage, créer un fichier JSON, par exemple :

```json
{"workers": [{"name": "worker-a", "status": "online", "queues": ["default"]}], "queues": [{"name": "default", "depth": 3}]}
```

Puis lancer `QUEUEWATCH_SNAPSHOT=/chemin/snapshot.json uv run --locked uvicorn queuewatch.app:app`.
Le fichier est lu une seule fois au démarrage et jamais modifié. Les deux listes
sont obligatoires ; les profondeurs doivent être des entiers positifs ou nuls.
Les noms des workers et des files doivent être uniques dans leurs listes ; les
noms des files associées aux workers ne peuvent pas être vides.
Un fichier absent ou invalide empêche le démarrage avec une erreur explicite.

Un worker peut inclure `"last_heartbeat": "2026-01-01T12:00:00Z"` dans
l'instantané JSON. L'horodatage doit inclure un fuseau horaire. `GET /heartbeats`
indique `fresh`, `stale`, `future` ou `unknown` pour chaque worker, selon l'heure
du serveur. Le seuil en secondes est réglable avec `stale_after_seconds` (60 par
défaut, strictement positif). Un heartbeat est périmé si son âge dépasse le seuil.
Ces données restent statiques jusqu'au redémarrage et ne prouvent pas la présence
d'un worker réel ; aucun broker n'est contacté.
La réponse inclut aussi `availability` : `offline` si le statut fourni est
`offline` ou si le heartbeat est périmé, `online` pour un statut `online` avec
heartbeat récent, et `unknown` sinon. Il s'agit d'une déduction à partir des
données fournies, et non d'une vérification de connexion. Une source personnalisée
peut fournir de nouveaux instantanés ; l'horloge de `create_app` est injectable
pour tester les changements d'état.

Un instantané peut aussi contenir une liste facultative `events` :

```json
{"workers": [], "queues": [], "events": [{"task_id": "task-1", "state": "retry", "occurred_at": "2026-01-01T12:00:00Z", "queue": "mail", "worker": "worker-a"}]}
```

`GET /events` renvoie ces observations dans l'ordre fourni, sans modification.
Chaque événement exige un identifiant, une file, un worker, un horodatage avec
fuseau et l'état `failure` ou `retry`. Plusieurs événements peuvent concerner
la même tâche. Les anciens instantanés produisent une liste vide ; une source
personnalisée sans méthode `events()` renvoie HTTP 501 pour cette route. Ces
données sont statiques et ne constituent pas un historique Celery en direct.

Un instantané peut inclure `"scheduled"`, liste de tâches prévues avec
`task_id`, `name`, `queue` et `eta` (horodatage avec fuseau obligatoire).
`GET /scheduled` et la vue « Tâches prévues » affichent ces observations en
lecture seule. Un ancien instantané donne une liste vide ; une source sans
support renvoie 501. Ces données synthétiques ne programment aucune tâche et
ne prouvent pas l'état d'un ordonnanceur réel.

## Alertes de profondeur

`GET /queue-worker-diagnostics` compare les profondeurs aux files déclarées
par les workers. Pour chaque file, `empty` indique une profondeur nulle,
`served` un worker déclaré en ligne, `unserved` une file non vide sans worker
déclaré en ligne, et `unknown` des données de workers indisponibles ou un statut
indéterminé pour cette file. Ces états décrivent uniquement les données fournies,
sans vérifier un worker réel. Une source sans profondeurs disponibles renvoie 503.
Si une source de workers échoue avec une erreur Redis, `/workers` et
`/heartbeats` renvoient 503 ; le diagnostic conserve les profondeurs disponibles
et indique une couverture inconnue pour les files non vides.
Cette route ne modifie ni les données ni les alertes de profondeur.

`QUEUEWATCH_QUEUE_THRESHOLDS='{"mail": 10, "default": 25}'` configure des
seuils facultatifs par nom de file (entiers positifs ou nuls). `GET /queue-alerts`
retourne uniquement les files configurées : `alert` lorsque la profondeur est
supérieure ou égale au seuil, `normal` en dessous, et `unknown` sans mesure ou
si la lecture Redis échoue. La profondeur est alors `null`. Sans seuil, la liste
est vide. Chaque requête réévalue l'état ; il n'y a ni historique ni notification.
Une source sans profondeur de files renvoie 501 sur `/queues` et des alertes
`unknown` pour les seuils configurés.
Une clé Redis absente reste indiscernable d'une liste vide avec `LLEN`.

## Interface locale

Avec Node.js 22.13 ou plus récent, installer les dépendances avec `npm ci`.
Lancer l'API sur `127.0.0.1:8000` comme indiqué ci-dessus, puis exécuter
`npm run dev` et ouvrir l'adresse locale affichée par Vite. Le bouton Actualiser
relit l'API ; il ne recharge pas le fichier JSON, lu uniquement au démarrage.
L'interface lit les routes `/workers`, `/queues`, `/heartbeats`, `/events`,
`/queue-alerts`, `/scheduled` et `/queue-worker-diagnostics` ; elle affiche les seuils et leur état sous forme de texte.
La couverture signalée comme desservie avertit si un worker déclaré en ligne
a un heartbeat périmé, futur ou inconnu, ou si les données nécessaires manquent.
Ce signalement ne change pas le diagnostic de l'API et ne prouve pas la connexion.
Une erreur est affichée sans masquer les autres données disponibles.
Les événements peuvent être filtrés localement par nom de file et par état ;
la réinitialisation affiche de nouveau tous les événements chargés.
La synthèse par file suit ces filtres : elle compte les événements d'échec et
de tentative, les tâches distinctes et celles ayant plusieurs événements de
tentative dans la même file parmi ces événements.
Elle décrit uniquement les données chargées, sans historique complet implicite.
La vue des tâches prévues compare chaque ETA à une référence UTC affichée,
prise lors du chargement réussi ; une échéance passée ne signifie pas un échec.
L'historique en mémoire de l'onglet conserve les dix derniers relevés non vides
de `/queues` ; une erreur ne crée aucun relevé. Il disparaît au rechargement ou
à la fermeture de l'onglet et ne constitue pas un historique persistant.
La variation compare deux collectes consécutives réussies, y compris les listes
vides ; après une erreur, deux nouvelles collectes réussies sont nécessaires.
Une file nouvelle ou absente n'est pas assimilée à une profondeur zéro.

`npm test` exécute les tests d'interface et `npm run build` génère les fichiers
dans `frontend/dist`. Pour servir ces fichiers compilés, configurer le serveur
web pour transmettre `/api/*` à l'API en retirant le préfixe `/api` ; le proxy
de développement Vite assure ce routage uniquement pendant `npm run dev`.

## Profondeur de listes Redis

En option, définir `QUEUEWATCH_REDIS_URL` et `QUEUEWATCH_REDIS_KEYS` (un tableau
JSON de clés Redis explicites) avant de lancer l'API, par exemple :

```sh
QUEUEWATCH_REDIS_URL=redis://127.0.0.1:6379/0 QUEUEWATCH_REDIS_KEYS='["mail","default"]' uv run --locked uvicorn queuewatch.app:app
```

La route `/queues` lit chaque clé avec `LLEN`, sans découverte ni modification
de données. Elle renvoie 503 si Redis est inaccessible ou si une clé n'est pas
une liste. Les clés et priorités Celery ne sont pas déduites : chaque clé est
rapportée séparément, et l'utilisateur doit les configurer selon son installation.
Les routes workers, heartbeats et events renvoient 501 avec cette source, car la
profondeur Redis ne permet pas de déduire ces informations. La source Redis et
`QUEUEWATCH_SNAPSHOT` sont exclusives. La connexion Redis est établie à la
première lecture ; utiliser un compte Redis limité à ces clés et à `LLEN`.
Si une lecture échoue pendant la collecte, `/queues` renvoie 503 pour l'ensemble
de la réponse plutôt qu'une liste partielle ou des zéros inventés. Une liste vide
dans un instantané signifie qu'aucune file n'a été fournie ; une profondeur zéro
est une observation. Avec Redis, `LLEN` renvoie zéro aussi bien pour une clé
absente que pour une liste vide : cette source ne distingue pas ces deux cas.

## Temps d'attente synthétiques

Un instantané peut inclure `waits`, liste facultative d'observations avec
`task_id`, `queue`, `enqueued_at` et `started_at` (horodatages avec fuseau).
Le début ne peut précéder la mise en file. `GET /wait-times` renvoie les
observations et leur attente en secondes, ainsi que le nombre, la moyenne et le maximum observé
par file. `available: false` indique un champ absent ; une liste explicitement
vide est disponible sans mesure, et zéro seconde est une mesure valide. Une
source ne prenant pas en charge ces observations renvoie 501. Aucun événement
retry n'est utilisé pour estimer ces temps ; aucune connexion broker n'est faite.
Le tableau affiche les moyennes, maximums et effectifs, ou précise si les données sont
absentes, vides ou indisponibles.
