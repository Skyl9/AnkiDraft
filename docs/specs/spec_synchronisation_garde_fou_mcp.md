# Spécification — Synchronisation réactive des actions et notifications contextuelles du Garde-Fou MCP

**ADR de référence :** [ADR 0066](../adr/0066-synchronisation-actions-et-notifications-garde-fou-mcp.md) · [ADR 0051](../adr/0051-rafraichissement-incremental-garde-fou-via-event-bus.md)  
**Glossaire :** [CONTEXT.md](../../CONTEXT.md) (*Synchronisation réactive des actions du Garde-Fou*, *Notification contextuelle de proposition MCP*, *Rafraîchissement incrémental*)  
**Statut :** prête pour découpage / implémentation TDD

---

## Problématique (Problem Statement)

Lorsque le serveur MCP soumet une proposition ou scelle un lot (`commit_staged_bundle`), une notification toast (« pop-up ») s'affiche à l'écran, mais les boutons permettant de valider ou de rejeter la proposition dans le sous-onglet **Garde-Fou & Validation** (`MCPGardeFouWidget`) restent figés dans leur état précédent (désactivés ou masqués) jusqu'à ce que l'utilisateur change de sous-onglet puis revienne sur le Garde-Fou (ce qui force l'appel à `reload_pending_patches()`).

Quatre causes techniques combinées expliquent ce comportement :
1. Les gestionnaires incrémentaux `_on_mcp_patch_staged()` et `_on_mcp_bundle_staged()` mettent à jour `badge_count` et `queue_updated`, mais ne recalculent ni l'état des boutons de lot (`btn_apply_all` « Tout valider », `btn_reject_all` « Tout rejeter »), ni les libellés des puces de filtre (`Attente (%1)`, `Annulés (%1)`).
2. Lorsqu'un bundle déjà affiché en état `building` passe à `pending` via `commit_staged_bundle`, `_on_mcp_bundle_staged()` met à jour `BundleHeaderItemWidget` puis exécute un `return` anticipé :
   - `BundleHeaderItemWidget._setup_ui()` tente de recréer un `QVBoxLayout` sur un widget qui en possède déjà un (avertissement Qt et badge d'en-tête non actualisé) ;
   - les instances `StagedPatchModel` en mémoire dans `self._patches` conservent leur ancien cache `p.bundle` (`status == "building"`) ;
   - le panneau de détail courant n'est pas actualisé (`btn_apply`, `btn_reject`, `btn_apply_bundle_all` restent désactivés/masqués).
3. `StagedPatchRegistry._notify_bundle_staged()` publie un `MCPBundleStagedEvent` sur `event_bus`, puis délègue à `mcp_events._notify_mcp_bundle_staged()` qui en republie un second (avec `status="pending"` par défaut même lors de `begin_bundle`).
4. `MainWindow._on_mcp_patch_staged()` appelle `MCPServerDashboardWidget.on_patch_staged()`, qui affiche toujours un toast même lorsque le sous-onglet Garde-Fou est déjà visible au premier plan (et en doublon avec `_on_mcp_patch_staged_toast_only()`).

---

## Solution proposée

Rendre la synchronisation des boutons, badges et notifications du Garde-Fou 100 % réactive et cohérente avec le rafraîchissement incrémental (ADR 0051), sans changement d'onglet ni `clear()` de l'arbre :

1. **Centraliser la synchronisation d'état dans `MCPGardeFouWidget._sync_action_states()`** et l'invoquer depuis `reload_pending_patches()`, `_on_mcp_patch_staged()`, `_on_mcp_bundle_staged()` et `_on_mcp_patch_aborted()`.
2. **Compléter la transition `building -> pending` dans `_on_mcp_bundle_staged()`** : recharger le bundle depuis SQLite, rafraîchir la référence `.bundle` des patchs en mémoire dans `self._patches`, actualiser l'en-tête `BundleHeaderItemWidget` via une méthode `update_bundle()` sans recréer de `QVBoxLayout`, et mettre à jour de façon non destructive les boutons du volet de détail courant (`_sync_detail_action_buttons()`).
3. **Auto-sélectionner la 1re proposition** si la file était vide (`was_empty`) pour rendre immédiatement accessibles le diff et les boutons de décision unitaires.
4. **Respecter le filtre « Annulés » (`aborted`)** : ne pas injecter de propositions `pending` dans l'arbre des annulés ni changer de filtre ; actualiser uniquement les puces de compteurs et le badge `queue_updated`.
5. **Unifier les événements et le toast contextuel** : supprimer la republication `event_bus` redondante dans `mcp_events._notify_mcp_bundle_staged()`, dédupliquer les toasts par `patch_id` dans `MCPServerDashboardWidget`, et masquer le toast uniquement lorsque le sous-onglet Garde-Fou est visible et actif au premier plan.

---

## User Stories (Extensives)

1. **En tant qu'utilisateur sur le sous-onglet Garde-Fou vide**, lorsqu'un agent MCP crée une proposition, je veux voir immédiatement la proposition apparaître, être sélectionnée dans le volet de détail et activer les boutons « Valider la modification », « Tout valider » et « Tout rejeter » sans changer d'onglet.
2. **En tant qu'utilisateur observant un Staged Bundle en préparation (`building`)**, lorsque l'agent appelle `commit_staged_bundle`, je veux que le badge du bundle passe à « X étapes » et que les boutons « Valider cette étape », « Tout valider le bloc » et « Tout valider » s'activent immédiatement, sans perdre une éventuelle retouche en cours dans le panneau de détail.
3. **En tant qu'utilisateur consultant le filtre « Annulés »**, lorsqu'une nouvelle proposition MCP arrive, je veux rester sur ma liste des annulés sans pollution visuelle tout en voyant le compteur « Attente (N) » et le badge du sous-onglet s'incrémenter.
4. **En tant qu'utilisateur travaillant dans une autre vue (Documents, Paquets) ou un autre sous-onglet MCP (Supervision, Catalogue, Activité)**, je veux recevoir un toast discret unique à l'arrivée d'une nouvelle proposition MCP, mais ne pas recevoir de pop-up redondante lorsque j'ai déjà les yeux sur le sous-onglet Garde-Fou actif.

---

## Décisions d'Implémentation

### 1. Coutures et interfaces impactées

| Composant | Fichier | Évolution ciblée |
| :--- | :--- | :--- |
| `BundleHeaderItemWidget` | `src/ankidraft/ui/views/consultant_view/widgets/mcp_garde_fou_widget.py` | Extraire `update_bundle(bundle: StagedBundleModel, pending_count: int) -> None` pour mettre à jour titre/badge en place sans recréer le `QVBoxLayout` principal (ou réinitialiser proprement les widgets internes). Mettre à jour aussi le header lorsqu'une étape est ajoutée à un bundle existant dans `_on_mcp_patch_staged()`. |
| `MCPGardeFouWidget` | `src/ankidraft/ui/views/consultant_view/widgets/mcp_garde_fou_widget.py` | Ajouter `_sync_action_states()`, `_sync_detail_action_buttons(patch)` et `_pending_queue_count()`. Corriger `_on_mcp_patch_staged()` et `_on_mcp_bundle_staged()`. |
| `MCPServerDashboardWidget` | `src/ankidraft/ui/views/consultant_view/widgets/mcp_dashboard_widget.py` | Ajouter `_is_garde_fou_actively_displayed()` et `_maybe_show_staged_toast(...)` avec déduplication par `patch_id` (`_toasted_patch_ids`). |
| `mcp_events` | `src/ankidraft/services/ai/mcp_events.py` | Supprimer la republication `event_bus.publish(MCPBundleStagedEvent(...))` dans `_notify_mcp_bundle_staged()` (parité stricte avec `_notify_mcp_patch_staged()`). |

### 2. Contrats et flux d'état dans `MCPGardeFouWidget`

- **Méthode `_sync_action_states() -> None` :**
  - Si `self._current_status_filter == "aborted"` :
    - Met à jour `self.badge_count` avec `len(self._patches)` (nombre d'annulés affichés).
    - Active/désactive `btn_restore_all` et `btn_clear_aborted` selon `len(self._patches) > 0` avec leurs infobulles `tr(...)`.
    - Appelle `_update_filter_chip_labels()`.
    - Émet `self.queue_updated.emit(self._pending_queue_count())` afin que le badge du sous-onglet Garde-Fou reflète toujours la file en attente réelle.
  - Si `self._current_status_filter == "pending"` :
    - `total_count = len(self._patches)`
    - `any_building = any(p.bundle and p.bundle.status == "building" for p in self._patches)`
    - Met à jour `self.badge_count` (`str(total_count)`, variante `"accent"` si `total_count > 0` sinon `"neutral"`).
    - Met à jour `self.btn_apply_all.setEnabled(total_count > 0 and not any_building)` et `self.btn_reject_all.setEnabled(total_count > 0)` avec les infobulles exactes (`"En attente de finalisation par l'agent IA (commit_staged_bundle)"` si `any_building`, etc.).
    - Appelle `_update_filter_chip_labels()` et émet `self.queue_updated.emit(total_count)`.

- **Méthode `_sync_detail_action_buttons(patch: StagedPatchModel) -> None` :**
  - Met à jour uniquement :
    - `lbl_detail_meta` (numéro d'étape / total / statut du lot),
    - l'état `setEnabled` / `setVisible` / `setText` / `setToolTip` de `btn_apply`, `btn_reject` et `btn_apply_bundle_all` (ainsi que `btn_delete_aborted`, `btn_restore_patch`, `abort_banner`, `badge_abort_status`),
    - selon `patch.status == "aborted"` et `is_building = bool(patch.bundle and patch.bundle.status == "building")`.
  - **Invariant :** ne rappelle pas `set_patch()` sur les vues polymorphes (`diff_viewer`, `create_view`, `note_type_view`, `deck_view`, `tag_view`, `deletion_view`) et ne réécrase pas `self._initial_modified_content`.
  - `_display_patch(patch)` appelle `_sync_detail_action_buttons(patch)` pour éviter toute duplication de logique.

- **Comportement de `_on_mcp_patch_staged(event: MCPPatchStagedEvent)` :**
  1. Si `self._current_status_filter == "aborted"` : ne pas insérer le patch dans l'arbre ; appeler `_update_filter_chip_labels()` et `self.queue_updated.emit(self._pending_queue_count())` puis retourner.
  2. Vérifier déduplication (`_notified_patch_ids`) et charger `patch = StagedPatchModel.get_or_none(...)`.
  3. Insérer l'item dans `self.patch_tree` (enfant du nœud bundle si `patch.bundle`, sinon standalone). Si rattaché à un nœud bundle existant, actualiser le `BundleHeaderItemWidget` via `update_bundle(patch.bundle, ...)`.
  4. Appeler `self._sync_action_states()`.
  5. Si `was_empty` et `self.patch_tree.count() > 0` : appeler `self.patch_tree.setCurrentRow(0)` (ce qui déclenche `_on_item_selection_changed` -> `_display_patch` et active le panneau de détail).

- **Comportement de `_on_mcp_bundle_staged(event: MCPBundleStagedEvent)` :**
  1. Si `event.status == "aborted"` : conserver `self.reload_pending_patches()` et retourner.
  2. Si `self._current_status_filter == "aborted"` : ne rien insérer dans l'arbre ; appeler `_update_filter_chip_labels()` et `self.queue_updated.emit(self._pending_queue_count())` puis retourner.
  3. Recharger `bundle = StagedBundleModel.get_or_none(StagedBundleModel.bundle_id == event.bundle_id)`.
  4. Si le nœud `bundle:{event.bundle_id}` existe déjà dans `self.patch_tree` :
     - Mettre à jour `BundleHeaderItemWidget.update_bundle(bundle, ...)`.
     - Réassigner `p.bundle = bundle` pour chaque `p` dans `self._patches` dont `p.bundle_id == bundle.id` (ou `p.bundle and p.bundle.bundle_id == bundle.bundle_id`).
     - Insérer les éventuelles étapes de `bundle.patches` non encore présentes dans `_notified_patch_ids`.
     - Appeler `self._sync_action_states()`.
     - Si `self._current_patch` appartient à ce bundle : réassigner `self._current_patch.bundle = bundle` et appeler `self._sync_detail_action_buttons(self._current_patch)`.
     - Si `self.patch_tree.currentItem() is None` et `self.patch_tree.count() > 0` : `self.patch_tree.setCurrentRow(0)`.
  5. Sinon (nouveau nœud bundle) : créer le nœud bundle et ses étapes manquantes, puis appeler `self._sync_action_states()`, et sélectionner la 1re ligne si `was_empty` ou `currentItem() is None`.

### 3. Notifications contextuelles dans `MCPServerDashboardWidget`

- **`_is_garde_fou_actively_displayed() -> bool` :**
  - Retourne `self.stacked_widget.currentIndex() == 1 and (self.isVisible() or not self.window().isVisible())`.
  - Garantit que :
    - si `MainWindow` est affichée sur une autre vue (ex. Documents), `self.window().isVisible()` est `True` et `self.isVisible()` est `False` ➔ le toast s'affiche même si le sous-onglet 1 était précédemment sélectionné ;
    - si l'utilisateur regarde le sous-onglet Garde-Fou dans `MainWindow`, le toast est masqué ;
    - dans les tests headless instanciant `MCPServerDashboardWidget` isolément sans `.show()`, `self.window().isVisible()` est `False`, donc le repli `currentIndex() == 1` reste préservé.
- **Déduplication (`_toasted_patch_ids: set[str]`) :**
  - `_on_mcp_patch_staged_toast_only(event)` et `on_patch_staged(data)` convergent vers `_maybe_show_staged_toast(patch_id, note_id, title)`.
  - Si `patch_id` a déjà déclenché un toast (ex. reçu d'abord par `event_bus` puis relayé par `mcp_daemon.signals.mcp_patch_staged`), ne pas afficher de second toast.

---

## Décisions de Test

Aux coutures publiques (`MCPGardeFouWidget`, `MCPServerDashboardWidget`, `StagedPatchRegistry` + `event_bus`) en mode headless `pytest-qt` avec base SQLite en mémoire :

1. **Suite existante à vérifier sans régression :**
   - `tests/ui/test_mcp_garde_fou_widget.py`
   - `tests/ui/test_mcp_dashboard_widget.py`
   - `tests/integration/test_mcp_staged_patch_e2e.py`
   - `tests/utils/test_event_bus.py`
2. **Nouveaux cas de non-régression à ajouter (dans `tests/ui/test_mcp_garde_fou_widget.py` et `tests/ui/test_mcp_dashboard_widget.py`) :**
   - **Patch standalone sur file vide via `MCPPatchStagedEvent` :** sans appeler `reload_pending_patches()`, vérifier que `btn_apply_all.isEnabled()`, `btn_reject_all.isEnabled()`, `btn_apply.isEnabled()`, `btn_reject.isEnabled()`, le compteur `chip_pending` et `detail_stack.currentIndex() == 1` passent immédiatement à l'état actif.
   - **Cycle complet Staged Bundle (`begin_bundle` ➔ `stage` ➔ `commit_bundle`) avec étape sélectionnée et édition en cours :**
     - Pendant `building` : `btn_apply_all`, `btn_apply`, `btn_reject` sont désactivés et `btn_apply_bundle_all` est masqué.
     - Simuler une modification utilisateur dans la vue de détail (`_get_current_modified_content()` modifié).
     - À l'appel de `StagedPatchRegistry.commit_bundle(bundle_id)` (via `event_bus`, sans changer d'onglet) : vérifier que `btn_apply_all`, `btn_apply`, `btn_reject` deviennent `True`, `btn_apply_bundle_all.isVisibleTo(widget)` devient `True`, le badge `BundleHeaderItemWidget` reflète le statut scellé (sans erreur de layout), et l'édition utilisateur en cours dans le panneau de détail est intacte.
   - **Réception de `MCPPatchStagedEvent` sous filtre `aborted` :** vérifier que l'arbre des annulés n'est pas pollué, que `chip_pending` s'incrémente, et que `queue_updated` émet le compte en attente réel.
   - **Parité `MCPBundleStagedEvent` (absence de doublon) :** vérifier que `StagedPatchRegistry.begin_bundle()` publie un seul `MCPBundleStagedEvent` (`status="building"`) et `commit_bundle()` un seul `MCPBundleStagedEvent` (`status="pending"`).
   - **Toast contextuel & déduplication :** vérifier que `show_toast` n'est pas appelé quand le sous-onglet Garde-Fou est actif au premier plan, qu'il est appelé quand un autre sous-onglet ou une autre vue est active, et qu'un même `patch_id` reçu via `event_bus` puis `on_patch_staged()` ne déclenche qu'un seul toast.

---

## Hors Périmètre (Out of Scope)

- Modification de la logique applicative des patchs dans `PatchApplierStrategy` ou `StagedOverlay`.
- Modification de la navigation principale de `MainWindow` ou bascule automatique d'onglet vers le Garde-Fou à l'arrivée d'une proposition.
- Ajout d'un mécanisme de rafraîchissement temps réel par polling SQLite (l'architecture repose exclusivement sur `event_bus` et `MCPServerSignals`).
