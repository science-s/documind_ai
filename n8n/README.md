# n8n — automatisation de DocuSense (étape 10)

Deux workflows, dans `workflows/` :

| Workflow | Déclenchement | Ce qu'il fait |
|---|---|---|
| `documind_depot.json` | toutes les minutes | Prend les fichiers PDF/PNG/JPEG déposés dans `depot/entrants/`, les envoie à l'API DocuSense, puis les range dans `traites/`, `a_verifier/` (+ alerte dans `ALERTES.txt`) ou `erreurs/`, avec une ligne dans `journal.csv` |
| `documind_rapport.json` | chaque soir à 18 h | Demande le rapport du jour à l'API et l'écrit dans `depot/rapports/rapport_AAAA-MM-JJ.txt` |

## Installation (une fois)

Prérequis : Docker Desktop lancé ; l'API DocuSense lancée avec `--host 0.0.0.0`, et `N8N_API_KEY` et
`N8N_OWNER_EMAIL` renseignés dans `.env`.

```powershell
mkdir n8n\depot\entrants
docker run -d --name n8n --restart unless-stopped -p 5678:5678 `
  -v n8n_data:/home/node/.n8n `
  -v "${PWD}\n8n\depot:/depot" `
  -e GENERIC_TIMEZONE=Africa/Casablanca -e TZ=Africa/Casablanca `
  -e N8N_RESTRICT_FILE_ACCESS_TO=/depot `
  -e "NODES_EXCLUDE=[]" `
  docker.n8n.io/n8nio/n8n:2.49.9
```

- `-v n8n_data:/home/node/.n8n` : les données de n8n (comptes, workflows) survivent à un redémarrage.
- `-v ...\n8n\depot:/depot` : le dossier de dépôt de Windows est visible dans n8n sous `/depot`.
- `N8N_RESTRICT_FILE_ACCESS_TO=/depot` : n8n ne peut lire et écrire QUE dans ce dossier.
- `NODES_EXCLUDE=[]` : réactive le bloc « Execute Command », désactivé par défaut depuis n8n 2.0
  (il sert à ranger les fichiers ; les noms de fichiers y sont protégés contre l'injection de commandes).

Puis, dans http://localhost:5678 :
1. Créer le compte propriétaire de n8n (local).
2. **Credentials → Add credential → Header Auth** : Name = `X-API-Key`, Value = la valeur de
   `N8N_API_KEY` ; nommer l'identifiant **Clé API DocuSense**.
3. **Workflows → Import from file** : `documind_depot.json`, puis `documind_rapport.json`.
   Dans chaque bloc HTTP (« Analyser avec DocuSense », « Demander le rapport »), choisir l'identifiant
   **Clé API DocuSense** s'il n'est pas déjà sélectionné, puis enregistrer.
4. **Publish** chaque workflow (un workflow non publié ne se déclenche pas).

Pour **mettre à jour** un workflow déjà importé : le supprimer puis importer la nouvelle version.
« Import from File » depuis un workflow ouvert AJOUTE les blocs au lieu de les remplacer.

## Utilisation

Copier un document dans `n8n\depot\entrants\`. Dans la minute, il disparaît et réapparaît dans
`traites\` ou `a_verifier\` ; le résultat est dans `journal.csv`, et le document est visible dans
l'interface DocuSense (compte `N8N_OWNER_EMAIL`).

L'API est jointe à l'adresse `http://host.docker.internal:8000` : c'est le nom sous lequel le
conteneur Docker voit l'ordinateur hôte.

Pour lire les fichiers texte produits (UTF-8) dans PowerShell 5 :
`Get-Content -Encoding UTF8 n8n\depot\rapports\rapport_AAAA-MM-JJ.txt`.
