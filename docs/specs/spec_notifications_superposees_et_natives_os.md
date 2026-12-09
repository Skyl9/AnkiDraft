# Spécification — Pile de toasts superposés et intégration native des notifications OS

**ADR de référence :** [ADR 0067](../adr/0067-pile-toasts-superposes-et-notifications-natives-os.md) · [ADR 0066](../adr/0066-synchronisation-actions-et-notifications-garde-fou-mcp.md)  
**Glossaire :** [CONTEXT.md](../../CONTEXT.md) (*Pile de cartes superposées*, *Critère d'activité applicative*, *Routage OS sélectif*, *Adaptateur de notification OS natif*)  
**Statut :** prête pour découpage en tickets (`/to-tickets`) et implémentation TDD

---

## Problématique (Problem Statement)

Le système actuel de notifications d'AnkiForge (`ToastManager` dans `src/ankidraft/ui/widgets/toast.py` et `SystemNotificationService` dans `src/ankidraft/services/system/notification_service.py`) présente quatre défauts majeurs qui dégradent l'expérience dès que plusieurs événements surviennent ou qu'AnkiForge n'est pas visible au premier plan :

1. **Notifications hors app défaillantes :** `SystemNotificationService` s'appuie uniquement sur `QSystemTrayIcon.showMessage()`, sans menu contextuel ni gestion du clic (`messageClicked`), sans regroupement natif ni pastille Dock/barre des tâches. Sur macOS (particulièrement en exécution CLI `uv run ankidraft`, mais aussi en bundle `.app` sans `CFBundleIdentifier` explicite ni intégration `UNUserNotificationCenter`), les bannières système échouent silencieusement ou génèrent une icône de barre de menus orpheline.
2. **Détection inexacte du premier plan & toasts parasites hors app :** `is_window_active(host_window)` teste `host_window.isActiveWindow()` et retourne `False` lorsqu'une boîte de dialogue modale/secondaire d'AnkiForge détient le focus. Inversement, `ToastManager.show()` instancie et affiche systématiquement un widget `Toast` (`Qt.WindowType.ToolTip`) et démarre son minuteur de 4 s même lorsque la fenêtre est minimisée, masquée ou en arrière-plan.
3. **Absence d'effet visuel empilé dans l'app :** `ToastManager` positionne jusqu'à 3 toasts en colonne plate et détruit immédiatement le plus ancien dès qu'un 4e arrive. Il n'existe ni effet de cartes superposées (cartes les unes derrière les autres), ni dépliage interactif au survol, ni file d'attente FIFO de débordement.
4. **Absence de filtrage sémantique vers l'OS :** `ToastManager.show()` transfère sans distinction les ~600 appels `show_toast()` vers `SystemNotificationService`, y compris les micro-confirmations synchrones locales (« Copié dans le presse-papiers »), risquant un spam du Centre de notifications OS.

---

## Solution proposée

Refondre l'architecture de notification en deux couches complémentaires et strictement cloisonnées entre **in-app** et **OS natif** :

1. **Frontière stricte Dans l'app vs Hors app visible (`is_app_foreground`) :**
   - Détecter si AnkiForge est actif au premier plan via `QApplication.activeWindow()` (englobant la fenêtre principale et ses dialogues) et l'état non minimisé/non masqué de la fenêtre cible.
   - Lorsque AnkiForge n'est **pas** actif au premier plan : **zéro toast flottant Qt** et **zéro file de replay** au retour ; délégation exclusive à `SystemNotificationService` (si l'événement est éligible `notify_os`) et mise à jour de la pastille compteur Dock/barre des tâches (remise à zéro automatique sur `QEvent.ApplicationActivate`).
2. **Pile de cartes superposées in-app (`Stacked Toast Deck` dans `ToastManager`) :**
   - Afficher jusqu'à **3 cartes superposées en Z-index** en bas à droite (la plus récente au premier plan en pleine taille/opacité, les 2 précédentes légèrement décalées vers le haut avec échelle réduite et ombre de profondeur).
   - Au survol de la pile : déplier fluidement les cartes en colonne lisible, mettre en pause tous les minuteurs d'expiration et afficher un bouton **« Tout fermer »** dès 2 cartes présentes.
   - Au-delà de 3 cartes simultanées : placer les notifications excédentaires en **file d'attente FIFO** avec indicateur de compteur `+N` sur la pile ; elles prennent le relais automatiquement à la fermeture des cartes de devant.
3. **Routage OS sélectif (`notify_os`) :**
   - Ajouter `notify_os: bool | None = None` et `category: str | None = None` / `nav_target: dict[str, Any] | None = None` à `show_toast()` et `ToastManager.show()`.
   - Par défaut (`notify_os=None`), seuls `WARNING` et `ERROR` sont relayés vers l'OS ; les événements asynchrones/majeurs (pipelines DAG, Garde-Fou MCP, import/export `.apkg`/`.colpkg`, ingestion/OCR, indexation RAG) déclarent explicitement `notify_os=True` avec leur catégorie et cible de navigation.
4. **Adaptateurs OS natifs (`OSNotificationBackend`) & Packaging :**
   - **macOS (`darwin`) :** `UNUserNotificationCenter` (`pyobjc-framework-UserNotifications`) lorsque l'application tourne en bundle `.app` identifié par `org.ankidraft.AnkiDraft` (`Info.plist`), avec autorisation demandée **à la demande** (jamais au démarrage à froid) et bouton **« Tester / Autoriser les notifications »** dans *Réglages → Général* ; repli transparent vers `osascript` en lancement CLI dev (`uv run ankidraft`), puis `QSystemTrayIcon`.
   - **Windows (`win32`) :** Toast WinRT natif (`winotify`) avec `AppUserModelID` explicite (`AnkiDraft.App`) et regroupement natif ; repli `QSystemTrayIcon`.
   - **Linux (`linux`) :** Notifications D-Bus (`org.freedesktop.Notifications` via `gdbus` / `notify-send`) avec `desktop-entry=ankidraft` et regroupement ; repli `QSystemTrayIcon`.
   - **Action au clic :** cliquer sur une notification OS restaure/focalise `MainWindow` (sur le thread principal Qt) et navigue vers la vue/sous-onglet cible via `MainWindow._on_view_selected` ou le bus d'événements.

---

## User Stories (Extensives)

1. **En tant qu'utilisateur travaillant dans AnkiForge**, lorsque 4 ou 5 notifications surviennent en rafale, je veux voir un paquet de cartes empilées les unes derrière les autres avec un badge `+2` (sans perte ni fermeture brutale), et pouvoir les déplier en colonne au survol pour toutes les lire ou cliquer « Tout fermer ».
2. **En tant qu'utilisateur survolant une notification in-app**, je veux que le compte à rebours de toute la pile se mette en pause tant que mon curseur reste sur la zone des notifications.
3. **En tant qu'utilisateur ayant minimisé AnkiForge ou basculé vers un autre logiciel (navigateur, Obsidian, terminal)**, lorsqu'un pipeline DAG se termine, échoue ou lorsqu'un agent MCP propose un patch, je veux recevoir une vraie notification native de mon OS (Centre de notifications macOS / Windows / Linux) sans qu'aucun toast Qt fantôme ne flotte ni ne s'accumule pour me submerger à mon retour.
4. **En tant qu'utilisateur recevant plusieurs alertes pendant mon absence**, je veux qu'elles se regroupent proprement dans le Centre de notifications de mon OS par catégorie (ex. MCP, Pipelines, Import/Export) et voir une pastille compteur sur l'icône du Dock / barre des tâches qui disparaît dès que je reviens sur AnkiForge.
5. **En tant qu'utilisateur cliquant sur une notification OS native**, je veux qu'AnkiForge revienne au premier plan (même s'il était minimisé) et m'amène directement dans la vue concernée (ex. Garde-Fou MCP ou vue Pipelines).
6. **En tant qu'utilisateur exécutant AnkiForge en développement (`uv run ankidraft`) sur macOS**, je veux recevoir les notifications natives via `osascript` sans erreur `UNUserNotificationCenter` ni création d'une icône de barre de menus vide sans menu.
7. **En tant qu'utilisateur dans *Réglages → Général***, je veux pouvoir tester l'envoi d'une notification OS (et déclencher l'autorisation système macOS sur demande si nécessaire) sans être interrompu par une popup d'autorisation au premier démarrage de l'application.

---

## Décisions d'Implémentation

### 1. Coutures et interfaces impactées

| Composant | Fichier | Évolution ciblée |
| :--- | :--- | :--- |
| `Toast`, `ToastManager`, `show_toast`, `show_import_toast` | `src/ankidraft/ui/widgets/toast.py` | Transformation de `ToastManager` en *Stacked Toast Deck* (3 cartes superposées + file FIFO + badge `+N` + bouton « Tout fermer » + expansion au survol), suppression de l'affichage Qt lorsque l'app n'est pas au premier plan, ajout de `notify_os`, `category`, `nav_target`. |
| `SystemNotificationService`, `OSNotificationBackend` | `src/ankidraft/services/system/notification_service.py` | Remplacement de l'usage exclusif de `QSystemTrayIcon` par une fabrique de backends OS (`MacOSUNBackend`, `MacOSOsascriptBackend`, `WindowsToastBackend`, `LinuxDBusBackend`, `QtTrayFallbackBackend`), gestion de `is_app_foreground()`, pastille Dock, autorisation à la demande, callback clic thread-safe. |
| `NotificationActivationRequestedEvent` | `src/ankidraft/utils/event_bus.py` | Nouvel événement typé (`view_id`, `data`) publié lors d'un clic sur notification OS pour restaurer la fenêtre et naviguer sur le thread principal Qt. |
| `MainWindow` | `src/ankidraft/ui/main_window.py` | Abonnement à `NotificationActivationRequestedEvent` (restauration `showNormal()` / `raise_()` / `activateWindow()` + navigation `_on_view_selected`), et réinitialisation de la pastille Dock sur `QEvent.ApplicationActivate` (filtre d'événements applicatif). |
| `GeneralSettingsTab` | `src/ankidraft/ui/widgets/settings_modal/tabs/general_tab.py` | Ajout d'un bouton d'action « Tester / Autoriser » dans la section *Notifications & Alertes* (conforme `DesignTokens` et i18n `tr()`). |
| Appels asynchrones clés | `mcp_dashboard_widget.py`, `pipelines_view`, `documents_view`, `album_viewer.py`, `main_window.py` | Passage explicite de `notify_os=True` (avec `category` et `nav_target`) sur les fins/échecs de tâches asynchrones et propositions MCP. |
| Packaging & Dépendances | `pyproject.toml`, `script/build_standalone.py`, `src/ankidraft/__main__.py` | Dépendances conditionnelles plateforme, injection `CFBundleIdentifier = org.ankidraft.AnkiDraft` dans `Info.plist` sur macOS Nuitka, `AppUserModelID` Windows et `setDesktopFileName("ankidraft")` Linux. |
| Documentation Design System | `DESIGN.md` | Documentation du *Stacked Toast Deck* (métriques de superposition, survol, bouton « Tout fermer » et badge `+N`). |

---

### 2. Contrats d'API et flux d'état

#### A. Contrat `show_toast` et `ToastManager.show` (`src/ankidraft/ui/widgets/toast.py`)

```python
class NotificationCategory(StrEnum):
    MCP = "mcp"
    PIPELINE = "pipeline"
    IMPORT_EXPORT = "import_export"
    INGESTION = "ingestion"
    RAG = "rag"
    SYSTEM = "system"
```

Signature rétrocompatible étendue :
```python
def show_toast(
    parent: QWidget | str | None,
    message: str | None = None,
    is_error: bool | None = None,
    level: ToastLevel | str | None = None,
    title: str = "",
    duration_ms: int = 4000,
    *,
    notify_os: bool | None = None,
    category: NotificationCategory | str = NotificationCategory.SYSTEM,
    nav_target: dict[str, Any] | None = None,
) -> Toast | None:
```

Règles d'orchestration dans `ToastManager.show(...)` :
1. **Résolution de `should_notify_os` :**
   - `True` si `notify_os is True` ;
   - `False` si `notify_os is False` ;
   - Si `notify_os is None` : `True` uniquement si `level_enum in (ToastLevel.WARNING, ToastLevel.ERROR)`.
2. **Détection premier plan vs hors app (`_should_display_in_app(host_window)`):**
   - Hors tests (`not notif_service._is_testing_environment()`), vérifie `notif_service.is_app_foreground(host_window)`.
   - En tests headless (`_is_testing_environment()`), vérifie `not (host_window is not None and host_window.isMinimized())` afin de préserver la compatibilité avec les tests unitaires existants qui n'appellent pas `.show()`/`.activateWindow()` sur un widget factice (sauf flag/patch explicite `is_app_foreground`).
   - **Si hors app :**
     - Aucun widget `Toast` n'est instancié ni ajouté à `_active_toasts` ou `_pending_queue`.
     - Si `should_notify_os` est `True`, délègue immédiatement à `notif_service.notify_if_background(host_window=host_window, title=effective_title, message=message, level=level_enum.value, category=str(category), nav_target=nav_target)`.
     - Retourne `None`.
3. **Pile de cartes superposées (quand in-app) :**
   - Capacité visuelle maximale en pile : `MAX_VISIBLE_TOASTS: int = 3`.
   - File FIFO de débordement : `_pending_queue: deque[_PendingToastSpec]`.
   - Si `len(_active_toasts) >= MAX_VISIBLE_TOASTS` :
     - Empiler la nouvelle spécification dans `_pending_queue` (FIFO, **sans fermer** les cartes actives).
     - Mettre à jour le badge `+N` sur la pile (`_overflow_badge`, affichant `+{len(_pending_queue)}`).
   - Sinon : créer le `Toast`, l'ajouter à `_active_toasts` (le dernier élément est la carte **frontale**, la plus récente) et recalculer la géométrie.
   - **Géométrie en mode compact (non survolé) :**
     - Ancrage en bas à droite de `host_window` (`margin_right=24`, `margin_bottom=24`).
     - Pour `depth = 0` (carte la plus récente, au premier plan via `raise_()`): pleine largeur (`340px`), `target_x = right_x - 340`, `target_y = bottom_y - h`, opacité `1.0`.
     - Pour `depth = 1, 2` (cartes derrière, plus anciennes) : décalées vers le haut (`offset_y = depth * 12px`) et légèrement recentrées/rétrécies visuellement (`width = 340 - depth * 16px`, `target_x = right_x - 340 + (depth * 8)`, `z-order` inférieur à la carte précédente).
     - **Invariant préservé :** comme les cartes les plus anciennes ont un `y` plus petit (plus hautes) que la carte frontale, `t1.y() < t2.y() < t3.y()` reste respecté en mode empilé comme en mode déplié.
   - **Mode déplié au survol (`_is_hovered = True`) :**
     - Détecté via un filtre d'événements / `enterEvent`/`leaveEvent` unifié (avec un léger hystérésis `QTimer` de ~120 ms sur `leave` pour éviter le clignotement lors du passage entre cartes).
     - Met en pause `_tick_timer` sur **toutes** les cartes de `_active_toasts`.
     - Déploie toutes les cartes de `_active_toasts` en colonne verticale sans chevauchement (`spacing = 10px`, largeur `340px`, alignées à droite) avec animation `QPropertyAnimation` (durée `0 ms` en tests).
     - Affiche une barre d'en-tête flottante compacte au-dessus de la colonne dès `len(_active_toasts) >= 2` ou `len(_pending_queue) > 0` portant le compteur `+{len(_pending_queue)}` (si > 0) et le bouton **« Tout fermer »** (`dismiss_all()`).
   - **Cycle de fermeture & promotion FIFO :**
     - Lorsqu'un `Toast` se ferme (`dismissed`), il est retiré de `_active_toasts`.
     - Si `_pending_queue` n'est pas vide, `popleft()` promeut immédiatement la notification suivante dans `_active_toasts` (et relance le positionnement).
     - `ToastManager.clear()` vide à la fois `_active_toasts`, `_pending_queue` et masque les contrôles auxiliaires (`_deck_header`).

#### B. Contrat `SystemNotificationService` & `OSNotificationBackend` (`src/ankidraft/services/system/notification_service.py`)

```python
class OSNotificationPayload(TypedDict, total=False):
    title: str
    message: str
    level: str            # "info" | "success" | "warning" | "error"
    category: str         # ex. "mcp", "pipeline", "import_export", "system"
    nav_target: dict[str, Any] | None  # {"view_id": "consultant", "data": {"subtab": 1}}
```

1. **Détection premier plan (`is_app_foreground(host_window: QWidget | None = None) -> bool`) :**
   - Retourne `False` si `QApplication.instance()` est `None`.
   - Si `host_window is not None` et `(host_window.isMinimized() or not host_window.isVisible())` : si `app.activeWindow()` est `None` ou égale à `host_window`, retourne `False`.
   - Retourne `app.activeWindow() is not None` (couvrant ainsi `MainWindow` et toute modale/fenêtre secondaire active d'AnkiForge).
   - Conserver `is_window_active(host_window)` en délégation rétrocompatible vers `is_app_foreground(host_window)` (ou comportement attendu par les tests existants — vérifier que `test_system_notification_service.py` reste 100 % vert ou mis à jour explicitement selon le nouveau contrat).
2. **Sélection du backend natif (`_resolve_backend()`) :**
   - `sys.platform == "darwin"` :
     - Vérifier si le processus tourne dans un bundle `.app` valide avec `CFBundleIdentifier` non vide (`Foundation.NSBundle.mainBundle().bundleIdentifier()`).
     - Si oui et `UserNotifications` disponible : `MacOSUNBackend` (`UNUserNotificationCenter.currentNotificationCenter()`, `UNMutableNotificationContent` avec `threadIdentifier = category`, `userInfo = nav_target`, et `UNUserNotificationCenterDelegate` pour traiter le clic et les bannières).
     - Sinon (exécution dev `uv run ankidraft` sans `.app`) : `MacOSOsascriptBackend` (`subprocess.run(["osascript", "-e", ...])` avec échappement strict des chaînes AppleScript sans injection — zéro shell `shell=True`, args en liste, validation `timeout=2`).
     - Repli final : `QtTrayFallbackBackend`.
   - `sys.platform == "win32"` :
     - `WindowsToastBackend` via `winotify` (`Notification(app_id="AnkiDraft", title=..., msg=...)`, groupement via `tag`/`group` et callback/lancement) ; repli `QtTrayFallbackBackend`.
   - `sys.platform.startswith("linux")` :
     - `LinuxDBusBackend` via `gdbus` / `notify-send` (`--app-name=AnkiDraft`, `-h string:desktop-entry:ankidraft`, `-h string:x-canonical-private-synchronous` / catégorie, urgence selon `level`) ; repli `QtTrayFallbackBackend`.
3. **Gestion de la permission macOS à la demande :**
   - Méthode `request_os_permission() -> bool` :
     - En mode test ou hors `MacOSUNBackend`, retourne `True` sans ouvrir de boîte système.
     - En `MacOSUNBackend`, appelle `UNUserNotificationCenter.requestAuthorizationWithOptions_completionHandler_` une seule fois (ou sur demande depuis Réglages), mémorise l'état en mémoire et ne bloque pas le thread UI.
     - Jamais appelée dans `__main__.py` ou `MainWindow.__init__`.
4. **Pastille compteur Dock / barre des tâches (`_unread_background_count`) :**
   - Incrémentée à chaque notification émise en arrière-plan (`SYSTEM` ou `DOCK_ONLY`).
   - Appliquée via `QGuiApplication.setBadgeNumber(count)` si disponible (Qt 6.5+), avec repli macOS `NSApp.dockTile().setBadgeLabel_(str(count) if count > 0 else "")` si PyObjC `AppKit` est chargé.
   - `clear_unread_badge()` remet `_unread_background_count = 0` et efface la pastille ; appelée par `MainWindow` sur `QEvent.ApplicationActivate`.
5. **Action au clic sur la notification OS (`_handle_notification_clicked(nav_target)`) :**
   - Doit être thread-safe (les callbacks PyObjC / WinRT / D-Bus pouvant survenir hors thread principal Qt) : publie `NotificationActivationRequestedEvent(view_id=..., data=...)` sur `event_bus` (qui assure le marshalling vers le thread principal Qt via `ensure_main_thread_invoker`).
   - `MainWindow` réceptionne `NotificationActivationRequestedEvent`, exécute `if self.isMinimized(): self.showNormal()`, `self.show()`, `self.raise_()`, `self.activateWindow()`, et si `view_id` est renseigné, appelle `self._on_view_selected(view_id, data)`.
   - `QtTrayFallbackBackend` connecte aussi `self._tray_icon.messageClicked` vers le dernier `nav_target` connu (et ne crée/n'affiche le `QSystemTrayIcon` que si le backend natif a échoué).

#### C. Adaptation des appels asynchrones existants (`notify_os=True`)

- `MCPServerDashboardWidget._on_mcp_patch_staged_toast_only` / `on_patch_staged` : `notify_os=True, category=NotificationCategory.MCP, nav_target={"view_id": "consultant", "data": {"subtab": 1}}`.
- `MainWindow` (fin/pause/échec de pipeline DAG et import `.apkg`/`.colpkg` via `show_import_toast`) : `notify_os=True, category=NotificationCategory.PIPELINE` ou `IMPORT_EXPORT`, avec `nav_target` approprié.
- `DocumentsView` / `AlbumViewer` (fin d'ingestion PDF/Marker, fin de transcription album, réindexation RAG) : `notify_os=True, category=NotificationCategory.INGESTION` / `RAG`.
- Tous les toasts `WARNING` et `ERROR` existants bénéficient automatiquement du routage OS en arrière-plan sans modifier chacun des 600 appels.

#### D. Packaging Nuitka & Métadonnées OS

- **`pyproject.toml` :** ajout de dépendances conditionnelles légères :
  - `"pyobjc-framework-UserNotifications>=10.0 ; sys_platform == 'darwin'"`
  - `"winotify>=1.1.0 ; sys_platform == 'win32'"`
- **`script/build_standalone.py` & `build_script/nuitka_config.json` :**
  - Sur `darwin` après la création du bundle `AnkiDraft.app`, s'assurer via `plistlib` que `Contents/Info.plist` contient `CFBundleIdentifier = "org.ankidraft.AnkiDraft"`, `CFBundleName = "AnkiDraft"` et `LSUIElement` absent/false (app avec icône Dock).
- **`src/ankidraft/__main__.py` :**
  - Sous Linux : `QGuiApplication.setDesktopFileName("ankidraft")`.
  - Sous Windows : appel `ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("AnkiDraft.App")` avant la création de `QApplication` (protégé par `contextlib.suppress(Exception)`).

---

### 3. Composants d'interface utilisateur

- **Pile superposée (`ToastManager` / `_ToastDeckHeader`) :**
  - Respect strict de `DESIGN.md` et `DesignTokens` (`BG_PANEL`, `BORDER_COLOR`, `TEXT_PRIMARY`, `TEXT_MUTED`, `ACCENT_PRIMARY`, `RADIUS_MD`) — aucune couleur en dur.
  - En-tête de pile compact (`_ToastDeckHeader`) affiché uniquement lorsqu'au moins 2 toasts sont actifs ou que `_pending_queue` > 0 : pilule `+N en attente` (si > 0) + bouton discret `Tout fermer` (`tr("Tout fermer")`), sans texte en f-string dans `tr()`.
- **Réglages → Général (`src/ankidraft/ui/widgets/settings_modal/tabs/general_tab.py`) :**
  - Sous la ligne `Notifications en arrière-plan :` (`cb_notif_mode`), ajouter une action `SecondaryButton(self.tr("Tester la notification"))` qui envoie une notification OS de démonstration via `SystemNotificationService.send_test_notification()` (déclenchant l'autorisation macOS à la demande si nécessaire, et affichant un toast de confirmation in-app si autorisé/envoyé).

---

## Décisions de Test

Stratégie de test exclusivement **déterministe et headless (`pytest` / `pytest-qt`)** sans aucun appel réel à `osascript`, `UNUserNotificationCenter`, `winotify`, `gdbus` ni boîte de dialogue système :

1. **Tests unitaires `ToastManager` (`tests/ui/widgets/test_toast.py`) :**
   - Rétrocompatibilité des tests existants (`test_toast_manager_stacking_and_reposition` avec `t1.y() < t2.y() < t3.y()`, `show_toast`, `show_import_toast`).
   - **Pile superposée & file FIFO :** émettre 5 toasts simultanés -> vérifier `len(_active_toasts) == 3`, `len(_pending_queue) == 2`, ordre vertical `t1.y() < t2.y() < t3.y()`, échelles/largeurs décroissantes en retrait, puis fermeture du toast frontal -> vérifier promotion automatique du 4e toast (`len(_active_toasts) == 3`, `len(_pending_queue) == 1`).
   - **Survol & bouton « Tout fermer » :** simuler l'état survolé -> vérifier que les `_tick_timer` de tous les toasts actifs sont arrêtés, que les cartes se déploient sans chevauchement (`t1.y() + t1.height() < t2.y()`), et que `dismiss_all()` vide à la fois `_active_toasts` et `_pending_queue`.
   - **Suppression hors app :** lorsque la fenêtre hôte est minimisée (ou hors premier plan avec contrôle actif), vérifier que `ToastManager.show()` retourne `None`, n'ajoute rien à `_active_toasts`/`_pending_queue`, et sollicite `SystemNotificationService.notify_if_background` uniquement si `notify_os=True` ou niveau `WARNING`/`ERROR`.
   - **Filtrage `notify_os` :** un `show_toast(..., level="info")` sans `notify_os=True` ne déclenche pas de notification OS même en arrière-plan ; un `show_toast(..., level="warning")` ou `show_toast(..., level="info", notify_os=True)` la déclenche.

2. **Tests unitaires `SystemNotificationService` (`tests/services/test_system_notification_service.py`) :**
   - **Détection `is_app_foreground` :** `True` quand une modale enfant est `activeWindow()` ; `False` quand `activeWindow()` est `None` ou que la fenêtre est minimisée/masquée.
   - **Sélection du backend (mocks plateforme) :**
     - macOS bundle `.app` (`bundleIdentifier() == "org.ankidraft.AnkiDraft"`) -> `MacOSUNBackend` (`threadIdentifier == category`, aucune sollicitation d'autorisation au startup) ;
     - macOS sans bundle (`uv run`) -> `MacOSOsascriptBackend` (`subprocess.run` mocké, vérification des arguments liste sans shell et échappement des guillemets) ;
     - échec du backend natif -> repli `QtTrayFallbackBackend` -> repli `QApplication.alert`.
   - **Pastille compteur Dock :** incrémentation à chaque notification émise en arrière-plan, réinitialisation à `0` via `clear_unread_badge()`.
   - **Clic notification & navigation (`NotificationActivationRequestedEvent`) :** simuler le callback de clic avec `nav_target={"view_id": "consultant", "data": {"subtab": 1}}` -> vérifier que `MainWindow` restaure la fenêtre et appelle `_on_view_selected("consultant", {"subtab": 1})`.

3. **Tests UI `GeneralSettingsTab` (`tests/ui/widgets/test_general_settings_tab.py` ou suite existante) :**
   - Vérifier la présence du bouton « Tester la notification » et le déclenchement mocké de `send_test_notification()`.

---

## Hors Périmètre (Out of Scope)

- Enregistrement d'un historique complet des toasts éphémères dans `NotificationMenuPopup` (la cloche TopBar reste dédiée aux diagnostics proactifs de la collection ; les notifications hors app sont gérées nativement par le Centre de notifications de l'OS).
- Notifications push distantes, synchronisation multi-appareils ou service d'arrière-plan persistant après fermeture complète du processus AnkiForge (`quit`).
- Signature notarisation Apple Developer ID / certificats Authenticode Windows (déjà couverts par la chaîne de release existante).
