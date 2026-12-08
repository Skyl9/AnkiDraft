# ADR 0066 : Synchronisation réactive des actions et notifications contextuelles du Garde-Fou MCP

**Statut :** accepté (cadrage architectural arrêté via `/grill-with-docs`)
**Date :** 2026-12-09
**Décideurs :** Tristan Rigaud-Humbert, Agent Antigravity
**Complète :** [ADR 0051 — Rafraîchissement incrémental du Garde-Fou MCP via Event Bus typé](0051-rafraichissement-incremental-garde-fou-via-event-bus.md)

---

## 1. Contexte & Constats Techniques

L'inspection de `MCPGardeFouWidget` (`src/ankidraft/ui/views/consultant_view/widgets/mcp_garde_fou_widget.py`), `MCPServerDashboardWidget` (`mcp_dashboard_widget.py`), `StagedPatchRegistry` (`src/ankidraft/services/ai/staged_patch_registry.py`), `mcp_events.py` et `MainWindow._on_mcp_patch_staged` (`src/ankidraft/ui/main_window.py`) a mis en évidence quatre défauts provoquant l'affichage d'un toast sans activation des boutons de validation ni mise à jour fiable avant un changement d'onglet :

1. **Boutons de lot (`btn_apply_all`, `btn_reject_all`) et puces de compteurs non resynchronisés en mode incrémental :**
   - `reload_pending_patches()` recalcule `any_building`, active/désactive `btn_apply_all` (« Tout valider ») et `btn_reject_all` (« Tout rejeter »), met à jour les infobulles et appelle `_update_filter_chip_labels()`.
   - Les gestionnaires incrémentaux `_on_mcp_patch_staged()` et `_on_mcp_bundle_staged()` mettent uniquement à jour `badge_count` et `queue_updated` : lorsque la file était vide (ou en état `building`), `btn_apply_all` et `btn_reject_all` restent désactivés jusqu'à ce qu'un changement de sous-onglet appelle `reload_pending_patches()`.

2. **Transition `building -> pending` incomplète lors de `commit_staged_bundle` (`_on_mcp_bundle_staged`) :**
   - Quand un bundle déjà présent en arbre (`status="building"`) est scellé (`status="pending"`), `_on_mcp_bundle_staged()` met à jour `BundleHeaderItemWidget` puis exécute un **`return` anticipé**.
   - Les instances `StagedPatchModel` en mémoire dans `self._patches` conservent l'ancienne référence `p.bundle` (`status == "building"`), les boutons globaux ne sont pas réévalués, et si une étape du bundle est affichée dans le volet de détail, `btn_apply`, `btn_reject` et `btn_apply_bundle_all` restent désactivés/masqués.

3. **Double publication de `MCPBundleStagedEvent` :**
   - `StagedPatchRegistry._notify_bundle_staged()` publie un `MCPBundleStagedEvent` avec le `status` réel (ex. `"building"`), puis appelle `mcp_events._notify_mcp_bundle_staged()`, qui publie un second `MCPBundleStagedEvent` sur `event_bus` (avec `status="pending"` par défaut même lors de `begin_bundle`).

4. **Toast affiché en double ou alors que l'onglet Garde-Fou est déjà actif :**
   - `MCPServerDashboardWidget._on_mcp_patch_staged_toast_only()` masque le toast lorsque `self.stacked_widget.currentIndex() == 1`, mais `MainWindow._on_mcp_patch_staged()` appelle `mcp_dashboard.on_patch_staged(data)` qui affiche un toast inconditionnellement, même lorsque l'utilisateur observe déjà le sous-onglet Garde-Fou.

---

## 2. Décisions d'Architecture & d'Ergonomie

Suite aux arbitrages du 2026-12-09 (`/grill-with-docs`) :

### 1. Synchronisation incrémentale centralisée et suppression du doublon `MCPBundleStagedEvent`
- Conserver le rafraîchissement incrémental introduit par l'ADR 0051 (pas de `clear()` sur chaque événement).
- Extraire dans `MCPGardeFouWidget` une méthode dédiée de synchronisation (`_sync_action_states()`) chargée de recalculer `any_building`, l'état activé/infobulle de `btn_apply_all` et `btn_reject_all` (ou `btn_restore_all`/`btn_clear_aborted`), les puces `chip_pending`/`chip_aborted` (`_update_filter_chip_labels()`), le `badge_count` et le signal `queue_updated`.
- Appeler cette synchronisation depuis tous les chemins d'évolution de la file (`reload_pending_patches`, `_on_mcp_patch_staged`, `_on_mcp_bundle_staged`, `_on_mcp_patch_aborted`).
- Lors de la mise à jour d'un bundle existant dans `_on_mcp_bundle_staged()` (transition `building -> pending`), recharger `bundle` depuis SQLite, rafraîchir la référence `.bundle` des patchs en mémoire dans `self._patches` et supprimer le `return` anticipé qui court-circuitait la synchronisation.
- Supprimer la republication redondante sur `event_bus` dans `mcp_events._notify_mcp_bundle_staged()` (parité stricte avec `_notify_mcp_patch_staged()`).

### 2. Sélection automatique et rafraîchissement non destructif du panneau de détail
- Si la file était vide avant l'arrivée d'une proposition (`was_empty`), sélectionner automatiquement le premier élément sélectionnable afin d'afficher immédiatement son diff et ses boutons d'action.
- Lorsqu'un bundle passe de `building` à `pending` alors qu'une de ses étapes est déjà affichée dans le volet de détail (`self._current_patch`), mettre à jour immédiatement l'état, le libellé, l'infobulle et la visibilité des boutons `btn_apply`, `btn_reject` et `btn_apply_bundle_all` **sans réinitialiser ni écraser une éventuelle édition utilisateur en cours** dans les vues de détail.

### 3. Comportement lorsque le filtre « Annulés » (`aborted`) est actif
- Si un événement `MCPPatchStagedEvent` ou `MCPBundleStagedEvent` (`status != "aborted"`) survient alors que `self._current_status_filter == "aborted"`, **ne pas basculer automatiquement le filtre** et **ne pas injecter** d'éléments `pending`/`building` dans l'arbre des annulés.
- Mettre uniquement à jour les compteurs des puces (`Attente (%1)`, `Annulés (%1)`) et le badge du sous-onglet Garde-Fou (`queue_updated` avec le décompte réel en attente) ; l'arbre et les boutons de validation se synchronisent dès que l'utilisateur revient sur « Attente ».

### 4. Toast contextuel (masqué uniquement sur le sous-onglet Garde-Fou actif)
- Unifier le déclenchement du toast de nouvelle proposition dans `MCPServerDashboardWidget` en évitant la double émission entre `event_bus` et `mcp_daemon.signals.mcp_patch_staged`.
- Masquer le toast lorsque le sous-onglet Garde-Fou est **visible et actif au premier plan** (`self.isVisible() and self.stacked_widget.currentIndex() == 1`), car l'utilisateur voit déjà l'arbre et les boutons s'actualiser en direct. Conserver le toast dans tous les autres cas (autre sous-onglet MCP ou autre vue principale).

---

## 3. Conséquences & Critères de Vérification

- **Fin de la désynchronisation :** l'arrivée d'un patch standalone ou le scellement d'un bundle (`commit_staged_bundle`) active immédiatement « Tout valider », « Tout rejeter », « Valider cette étape » et « Tout valider le bloc » sans changer d'onglet.
- **Intégrité des vues :** le filtre « Annulés » reste isolé des arrivées `pending`, et aucune édition en cours dans le panneau de détail n'est perdue lors du scellement d'un bundle.
- **Tests headless ciblés (`pytest-qt`) :** couvrir l'arrivée d'un patch sur file vide, la transition `building -> pending` d'un bundle avec étape sélectionnée (préservant l'édition), l'arrivée sous filtre `aborted`, et la visibilité du toast selon le sous-onglet actif.
