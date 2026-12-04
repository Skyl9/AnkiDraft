---
title: Installer AnkiDraft
description: "Téléchargez, installez et mettez à jour AnkiDraft sur macOS, Windows et Linux. La signature Ed25519 est vérifiée lorsqu'elle est publiée avec la release."
---

AnkiDraft est une application de bureau autonome. Vous n'avez pas besoin d'installer Python ni aucun outil de développement sur votre ordinateur.

## 1. Télécharger l'installateur (dernière version)

Rendez-vous sur la [page d'accueil d'AnkiDraft](https://ankidraft.app/fr/#telecharger) ou directement sur la [dernière release GitHub](https://github.com/Skyl9/AnkiDraft/releases/latest) pour télécharger automatiquement le paquet correspondant à votre système :

| Système | Formats publiés (`releases/latest`) | Configuration requise |
| :--- | :--- | :--- |
| **macOS** | Image disque `.dmg` (Apple Silicon) ou archive `.zip` | macOS 13 (Ventura) ou supérieur, puce Apple Silicon (M1/M2/M3/M4) |
| **Windows** | Archive portable `.zip` (release v1.5.2) | Windows 10 ou Windows 11 (64 bits) |
| **Linux** | Exécutable portable `.AppImage` ou archive `.tar.gz` | x86_64 |

## 2. Procédure par système d'exploitation

### Sur macOS
1. Double-cliquez sur l'image disque `.dmg` téléchargée depuis la [dernière release](https://github.com/Skyl9/AnkiDraft/releases/latest).
2. Faites glisser l'icône de l'application vers le dossier **Applications**.
3. **Premier lancement :** la signature et la notarisation dépendent de la configuration des secrets Apple pour la release. Si macOS affiche une alerte Gatekeeper :
   - Ouvrez **Réglages Système** → **Confidentialité et sécurité**, descendez jusqu'à la section **Sécurité** et cliquez sur **Ouvrir quand même** pour AnkiDraft (ou faites **Clic droit** → **Ouvrir** sur l'icône dans Applications).
   - Cette manipulation n'est nécessaire **qu'une seule fois** pour l'application installée.

### Sur Windows
1. Décompressez l'archive portable `.zip` puis lancez l'exécutable principal.

### Sur Linux (AppImage)
1. Rendez le fichier `.AppImage` téléchargé exécutable :
   ```bash
   chmod +x *.AppImage
   ```
2. Lancez l'application en double-cliquant dessus ou en l'exécutant dans votre terminal.

:::note[Arch Linux]
Aucun paquet pacman ni dépôt pacman du projet n'est publié à ce jour. Utilisez l'AppImage ; l'installation et les mises à jour via pacman ne sont pas encore disponibles.
:::

## 3. Où sont stockées vos données ?

Toutes vos données restent localement sur votre disque dur, dans votre dossier utilisateur :
- **macOS :** `/Users/<votre-nom>/.ankidraft/profiles/<nom_du_profil>/`
- **Windows :** `C:\Users\<VotreNom>\.ankidraft\profiles\<nom_du_profil>\`
- **Linux :** `/home/<votre-nom>/.ankidraft/profiles/<nom_du_profil>/`

Chaque profil contient :
- `ankidraft.db` : votre base de cartes, documents et historiques.
- `media/` : les images et fichiers audio attachés à vos flashcards.
- `backups/` : les instantanés automatiques de secours (jusqu'à 5 sauvegardes récentes conservées au démarrage et avant toute opération sensible).
- `staging/` : la zone de travail isolée pour les échanges temporaires et lots MCP.

## 4. Mises à jour automatiques

AnkiDraft vérifie automatiquement si une nouvelle version est disponible. L’utilisateur lance le téléchargement depuis la boîte de mise à jour. AnkiDraft compare l’empreinte SHA-256 du téléchargement à celle du manifeste (`checksums.txt`) et vérifie la signature Ed25519 (`checksums.txt.sig`) lorsqu’elle est publiée.

Sur Arch Linux, le mécanisme intégré peut remplacer l’AppImage si elle se trouve dans un dossier où l’utilisateur peut la remplacer et si la nouvelle version contient une AppImage compatible. Le parcours de mise à jour reste à valider sur Arch Linux.

## 5. Signaler un problème ou proposer une amélioration

Si vous rencontrez un bug, si votre système d'exploitation n'est pas encore disponible ou si vous souhaitez proposer une amélioration, n'hésitez pas à ouvrir un ticket sur [GitHub Issues](https://github.com/Skyl9/AnkiDraft/issues).
