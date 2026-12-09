# ADR 0067 : Pile de cartes superposées in-app et intégration native des notifications OS

**Statut :** accepté (cadrage architectural arrêté via `/grill-with-docs`)
**Date :** 2026-12-09
**Décideurs :** Tristan Rigaud-Humbert, Agent Antigravity
**Complète :** [ADR 0066 — Synchronisation réactive des actions et notifications contextuelles du Garde-Fou MCP](0066-synchronisation-actions-et-notifications-garde-fou-mcp.md)

---

## 1. Contexte & Constats Techniques

L'inspection du système actuel de notifications (`src/ankidraft/ui/widgets/toast.py`, `src/ankidraft/services/system/notification_service.py`, `src/ankidraft/ui/widgets/settings_modal/tabs/general_tab.py`, `build_script/nuitka_config.json` et `pyproject.toml`) a mis en évidence quatre limitations majeures :

1. **Défaillance des notifications lorsque AnkiForge n'est pas visible (`SystemNotificationService`) :**
   - `SystemNotificationService._emit_system_tray_message()` repose exclusivement sur `QSystemTrayIcon.showMessage(title, message)`, sans menu contextuel ni connexion au signal `messageClicked`, sans distinction de gravité (`MessageIcon`), et sans regroupement natif ni pastille Dock/barre des tâches.
   - Sur macOS, `QSystemTrayIcon.showMessage()` est peu fiable (dépendant d'une icône de barre de menus créée à la volée, inopérant ou muet en lancement non bundlé `uv run ankidraft`, et dépourvu d'intégration `UNUserNotificationCenter`). De plus, `build_script/nuitka_config.json` génère un bundle `--macos-create-app-bundle` sans déclarer explicitement de `CFBundleIdentifier` stable (`org.ankidraft.AnkiDraft`).
   - Sous Windows, aucun `AppUserModelID` explicite n'est déclaré pour l'identification dans le Centre de notifications.

2. **Détection inexacte du statut « dans l'app » vs « hors app visible » :**
   - `SystemNotificationService.is_window_active(host_window)` appelle `host_window.isActiveWindow()` : si une boîte de dialogue secondaire ou modale d'AnkiForge détient le focus (ex. `SettingsWindow`, `BatchSliceComposerDialog`), `host_window.isActiveWindow()` renvoie `False` bien qu'AnkiForge soit activement au premier plan.
   - Inversement, `ToastManager.show()` instancie et affiche inconditionnellement un `Toast` (`Qt.WindowType.ToolTip`) et lance son minuteur de 4 s même lorsque la fenêtre hôte est minimisée, masquée ou hors premier plan, entraînant des fenêtres flottantes parasites ou expirées avant même d'être vues.

3. **Absence d'effet visuel de cartes empilées (`ToastManager`) :**
   - `ToastManager` positionne jusqu'à `MAX_ACTIVE_TOASTS = 3` toasts en colonne verticale espacée, puis ferme brutalement le plus ancien dès qu'une 4e notification survient simultanément. Aucun effet visuel de cartes superposées (façon *deck* Sonner / macOS) ni file d'attente FIFO n'existent.

4. **Absence de filtrage sémantique sur les ~600 appels `show_toast()` :**
   - `ToastManager.show()` relaie sans distinction vers l'OS la totalité des `show_toast()` (y compris des micro-confirmations synchrones locales telles que « Copié dans le presse-papiers »), générant du bruit si les notifications OS deviennent réellement natives et persistantes.

---

## 2. Décisions d'Architecture & d'Ergonomie

Suite aux arbitrages du 2026-12-09 (`/grill-with-docs`) :

### 1. Frontière nette « Dans l'app » vs « Hors app visible » (zéro stack différé hors app)
- **Critère unifié `is_app_foreground()` :** AnkiForge est considéré au premier plan si et seulement si `QApplication.activeWindow()` est non nul (couvrant ainsi la fenêtre principale *et* toute fenêtre/boîte de dialogue enfant d'AnkiForge) et que la fenêtre cible n'est ni masquée ni minimisée (`not isHidden() and not isMinimized()`).
- **Hors app visible (`is_app_foreground() == False`) :**
  - **Zéro toast flottant Qt** : `ToastManager` ne crée ni n'affiche aucun widget `Toast` flottant et ne conserve **aucune file de replay** au retour dans l'application.
  - **Délégation exclusive à l'OS + badge Dock** : si l'événement est éligible au routage OS (voir §3), il est transmis au backend natif de l'OS et incrémente la pastille compteur sur l'icône Dock / barre des tâches.
  - **Remise à zéro automatique :** dès qu'AnkiForge redevient actif au premier plan (`QEvent.ApplicationActivate`), le compteur de pastille Dock/barre des tâches est réinitialisé à zéro.

### 2. Pile de cartes superposées in-app (`Stacked Toast Deck`)
- Lorsque plusieurs notifications surviennent simultanément alors qu'AnkiForge est au premier plan, `ToastManager` affiche une **pile de cartes superposées** (façon Sonner / macOS) :
  - **Mode compact par défaut :** jusqu'à **3 cartes visibles** superposées en Z-index — la carte la plus récente au premier plan en pleine opacité/échelle, les 2 cartes suivantes décalées verticalement derrière elle avec un léger rétrécissement d'échelle et une ombre de profondeur.
  - **Dépliage interactif au survol :** le survol de la pile déploie fluidement les cartes en colonne lisible, **met en pause les minuteurs d'expiration** de toutes les cartes de la pile, et affiche une action **« Tout fermer »** dès qu'au moins 2 cartes sont présentes.
  - **File FIFO de débordement (`+N`) :** au-delà de 3 notifications simultanées, les notifications excédentaires patientent dans une file FIFO interne (jamais fermées prématurément) avec un badge compteur `+N` sur la pile, et prennent le relais automatiquement à mesure que les cartes de devant sont fermées ou expirent (ou s'affichent lors du dépliage si applicable).

### 3. Politique de routage OS sélectif (`notify_os`)
- Ajouter un paramètre explicite optionnel `notify_os: bool | None = None` à `show_toast()` et `ToastManager.show()` :
  - `notify_os=True` sur les événements asynchrones / tâches de fond majeures : fin, pause ou échec de pipeline DAG, propositions et bundles du Garde-Fou MCP, fin d'import/export `.apkg`/`.colpkg`, fin d'ingestion/OCR, fin d'indexation RAG.
  - Lorsque `notify_os is None` (défaut rétrocompatible) : routage automatique vers l'OS uniquement pour les niveaux `ToastLevel.WARNING` et `ToastLevel.ERROR` ; les micro-confirmations synchrones `INFO`/`SUCCESS` restent strictement in-app.
  - `notify_os=False` force une notification strictement locale, quel que soit le niveau.
- Conserver les 3 modes utilisateur existants dans *Réglages → Général → Notifications en arrière-plan* (`SYSTEM`, `DOCK_ONLY`, `DISABLED`).

### 4. Backends OS natifs multiplateformes, regroupement, action au clic & permissions
- Structurer `SystemNotificationService` autour d'un contrat `OSNotificationBackend` sélectionné selon la plateforme (avec repli automatique gracieux vers `QSystemTrayIcon` puis `QApplication.alert`) :
  - **macOS (`darwin`) :**
    - En exécution bundle `.app` (Nuitka prod avec `CFBundleIdentifier` = `org.ankidraft.AnkiDraft`) : utilisation native de `UserNotifications` (`UNUserNotificationCenter` via dépendance conditionnelle `pyobjc-framework-UserNotifications ; sys_platform == 'darwin'`), supportant le regroupement natif par catégorie (`threadIdentifier`, ex. `mcp`, `pipeline`, `import_export`, `system`) et le rappel au clic via `UNUserNotificationCenterDelegate`.
    - En exécution CLI dev non bundlée (`uv run ankidraft`) où `UNUserNotificationCenter` est indisponible sans bundle : repli automatique vers `osascript` (`display notification ... with title ...`) sans apparition d'icône tray orpheline, puis vers `QSystemTrayIcon` en dernier recours.
    - **Autorisation à la demande :** ne jamais solliciter la permission macOS au premier démarrage à froid ; déclencher `requestAuthorizationWithOptions` uniquement à la première notification OS éligible ou sur clic explicite sur un bouton **« Tester / Autoriser les notifications »** dans *Réglages → Général*.
  - **Windows (`win32`) :** Toast WinRT natif (ex. `winotify` / API WinRT en dépendance conditionnelle `sys_platform == 'win32'`) avec `AppUserModelID` dédié (`AnkiDraft.App`), regroupement par `group`/`tag`, et callback d'activation de fenêtre au clic ; repli `QSystemTrayIcon`.
  - **Linux (`linux`) :** notification D-Bus `org.freedesktop.Notifications` (ou `notify-send` / `gdbus`) avec `desktop-entry=ankidraft`, catégorie/hint de regroupement et action par défaut au clic ; repli `QSystemTrayIcon`.
- **Action au clic & payload de navigation :** toute notification OS transporte optionnellement un contexte de navigation (`target_view`, `target_tab`, `entity_id`) permettant au clic de restaurer/focaliser `MainWindow` (`showNormal()`, `raise_()`, `activateWindow()`) et de basculer directement sur la vue ou le sous-onglet concerné (ex. Garde-Fou MCP ou Historique Pipelines).
- **Isolation des tests :** en environnement de test (`ANKIFORGE_ENV=testing`, `QT_QPA_PLATFORM=offscreen`, `PYTEST_CURRENT_TEST`), aucun appel réel aux démons OS, `osascript`, PyObjC ou boîtes d'autorisation n'est exécuté ; les traces d'émission, le routage `thread_id`, le payload de clic et le compteur de badge Dock sont exposés de façon déterministe pour les assertions `pytest`.

---

## 3. Conséquences & Critères de Vérification

- **Packaging Nuitka (`build_script/nuitka_config.json` & `script/build_standalone.py`) :** déclarer l'identifiant macOS `org.ankidraft.AnkiDraft` (`CFBundleIdentifier`) et embarquer les dépendances conditionnelles plateforme sans impacter les autres OS ni les tests headless.
- **Documentation & Design System :** documenter le comportement du *Stacked Toast Deck* et du bouton « Tout fermer » dans `DESIGN.md` lors de l'implémentation.
- **Prochaine étape recommandée :** rédiger la spécification technique détaillée (`/to-spec`) couvrant les signatures de `ToastManager`, le contrat `OSNotificationBackend`, les cas limites multi-écrans/multi-OS et le plan de tests headless `pytest-qt`.
