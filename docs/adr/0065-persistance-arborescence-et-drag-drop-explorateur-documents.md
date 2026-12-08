# ADR 0065 : Persistance d'état et glisser-déposer avec défilement vertical dans l'explorateur de documents

**Statut :** accepté (cadrage architectural arrêté via `/grill-with-docs`)
**Date :** 2026-12-09
**Décideurs :** Tristan Rigaud-Humbert, Agent Antigravity

---

## 1. Contexte & Constats Techniques

L'inspection du code source de `DocumentsView` (`src/ankidraft/ui/views/documents_view/view.py`), de `DocumentTreeWidget` (`src/ankidraft/ui/views/documents_view/widgets/tree_widget.py`) et de `FileDropMixin` (`src/ankidraft/ui/views/documents_view/utils.py`) a mis en évidence deux défauts structurels dans l'explorateur de documents :

1. **Réinitialisation systématique de l'affichage de l'arborescence lors de tout changement :**
   - `DocumentsView.refresh_data()` (appelé après tout déplacement, création, renommage, suppression, import unitaire ou par lot, modification d'album ou mutation MCP) exécute `self.tree_explorer.clear()`, reconstruit intégralement l'arbre depuis `FolderModel` et `DocumentModel`, puis appelle inconditionnellement `self.tree_explorer.expandAll()`.
   - En conséquence, tous les dossiers précédemment repliés par l'utilisateur sont immédiatement redépliés, la position de défilement vertical est perdue (sauf restauration partielle dans `apply_mcp_mutation()`), et la sélection courante n'est pas systématiquement préservée (notamment après `_on_item_moved()`).
   - De même, `DocumentTreeWidget.filter_text()` déplie les parents des résultats pendant une recherche (`item.setExpanded(True)`), mais ne restaure pas l'état plié/déplié d'avant-recherche lorsque la requête est effacée (contrairement au motif déjà utilisé dans `DeckSelectWindow._pre_search_expanded_ids`).

2. **Impossibilité pratique de glisser-déposer des dossiers dans une grande arborescence :**
   - `DocumentTreeWidget` active `DragDropMode.InternalMove` et s'appuie uniquement sur le comportement natif de `QAbstractItemView` (`ScrollPerItem`, `autoScrollMargin` par défaut de 16 px).
   - Pendant une session de drag synchrone (`QDrag.exec()`, notamment sur macOS), le défilement au trackpad/molette est neutralisé et la zone native d'auto-scroll de 16 px (réduite visuellement par le padding QSS) ne déclenche pas de défilement continu exploitable vers les dossiers situés hors de la zone visible.
   - Par ailleurs, lorsque l'arborescence remplit toute la hauteur visible, `self.itemAt(event.position().toPoint())` retourne toujours un item : il devient impossible de déposer un sous-dossier à la racine par glisser-déposer, et aucune alternative par menu contextuel (« Déplacer vers… ») n'existe.

---

## 2. Décisions d'Architecture & d'Ergonomie

Suite aux arbitrages du 2026-12-09 (`/grill-with-docs`) :

### 1. Périmètre ciblé sur l'explorateur principal (`DocumentsView`)
- L'évolution porte exclusivement sur l'explorateur principal (`DocumentsView` / `DocumentTreeWidget`).
- La modale ponctuelle `DocumentSelectWindow` (`src/ankidraft/ui/components/document_select_window.py`) reste hors périmètre pour ce chantier.

### 2. Persistance par profil de l'état plié/déplié des dossiers (`SettingRepository`)
- L'état d'expansion des dossiers est persisté par profil utilisateur en base SQLite via `SettingRepository` (clé dédiée sous catégorie UI/documents, stockant la liste des identifiants de dossiers explicitement repliés).
- **Convention « déplié par défaut » :** tout dossier sans entrée dans l'ensemble des dossiers repliés (profil existant avant migration ou dossier nouvellement créé) reste déplié par défaut, évitant toute fermeture brutale d'une bibliothèque existante et garantissant la visibilité immédiate des nouveaux dossiers.
- Lors de chaque suppression de dossier ou rafraîchissement, les identifiants obsolètes sont purgés de l'ensemble persisté.
- Une écriture atomique/débouncée met à jour le réglage lorsqu'un dossier est replié ou déplié interactivement par l'utilisateur (`itemExpanded` / `itemCollapsed`, hors phases programmatiques de reconstruction ou de filtrage).

### 3. Préservation intégrale du contexte d'affichage sur `refresh_data()` et filtrage
- Chaque `refresh_data()` préserve et restaure :
  1. l'état plié/déplié de chaque dossier (sans `expandAll()` aveugle) ;
  2. la position du curseur de défilement vertical (`verticalScrollBar().value()`) ;
  3. la sélection active (dossier ou document courant, s'il existe encore après l'opération).
- Lorsqu'un dossier ou un document est **créé** ou **déplacé** dans un dossier cible, la chaîne de ses dossiers parents est automatiquement dépliée (et retirée des dossiers repliés) afin que l'élément créé ou déplacé reste immédiatement visible et sélectionnable.
- Lors d'une recherche dans `doc_search_input`, `DocumentTreeWidget.filter_text()` mémorise l'état d'expansion d'avant-recherche (`_pre_search_collapsed_ids` ou `_pre_search_expanded_ids`) avant de déplier les branches correspondantes, et le restaure intégralement dès que le champ de recherche est vidé.

### 4. Défilement vertical actif pendant le glisser-déposer (`DocumentTreeWidget`)
- Passage de l'arbre en mode `ScrollPerPixel` (`QAbstractItemView.ScrollMode.ScrollPerPixel`).
- Mise en place d'un mécanisme explicite d'auto-scroll piloté par `QTimer` dans `DocumentTreeWidget` pendant les événements `dragMoveEvent` internes (et externes si pertinent) :
  - zones actives élargies en haut et en bas du viewport (ex. ~36-44 px) ;
  - vitesse de défilement progressive proportionnelle à la proximité du bord ;
  - arrêt garanti du timer sur `dropEvent`, `dragLeaveEvent` et destruction du widget (sans fuite de timer dans les tests headless).

### 5. Ergonomie complète de déplacement de dossiers
- **Auto-déploiement au survol :** maintenir un élément glissé au-dessus d'un dossier replié pendant ~600 ms (`QTimer` dédié, réarmé à chaque changement d'item survolé et annulé au départ/dépôt) déplie temporairement ce dossier pour permettre le dépôt dans un sous-dossier profond.
- **Dépôt à la racine garanti :**
  - affichage contextuel d'une **zone de dépôt racine** dédiée (bandeau « Déposer à la racine » visible uniquement pendant un glisser-déposer interne) ;
  - ajout d'une marge/zone tampon en bas de l'arbre permettant également de déposer sous le dernier élément lorsque la liste dépasse la hauteur du panneau.
- **Alternative contextuelle accessible :** ajout d'une action **« Déplacer vers… »** dans le menu clic droit des dossiers et documents de `DocumentsView`, ouvrant un sélecteur de dossier cible incluant `Racine (aucun dossier)` et excluant automatiquement le dossier déplacé ainsi que ses descendants (prévention des cycles).

---

## 3. Conséquences & Suites

- **Prochaine étape recommandée :** rédiger la spécification technique détaillée (`/to-spec`) ou passer directement à l'implémentation TDD (`/implement` + `tdd` avec `pytest-qt` headless) sur `DocumentTreeWidget`, `DocumentsView` et `SettingRepository`.
- **Points de vigilance pour l'implémentation :**
  - Maintenir la séparation entre glisser-déposer de fichiers externes (`FileDropMixin`, `hasUrls()`) et glisser-déposer interne (`InternalMove`), déjà couverte par `tests/ui/test_documents_view_batch_import.py`.
  - Éviter toute réentrance de signaux (`blockSignals` ou drapeau `_is_restoring_tree_state`) pendant `refresh_data()` et `filter_text()` afin de ne pas corrompre l'état persisté en base.
  - Conserver un nettoyage déterministe de tous les `QTimer` dans les tests (`cleanup_qt_widgets` / `closeEvent` / `hideEvent`).
