# Couverture des systèmes et installation sur Arch Linux

Spécification P3 pour validation. Inventaire établi le 4 décembre 2026 à partir de la release publique `v1.5.2`, publiée le 16 novembre 2026, et du workflow local à la révision `bd12538b`. [Fichiers déclarés par l’API GitHub](https://api.github.com/repos/Skyl9/AnkiDraft/releases/latest) · [Release v1.5.2](https://github.com/Skyl9/AnkiDraft/releases/tag/v1.5.2)

## Problématique

Sur Arch Linux, un utilisateur peut récupérer une AppImage ou une archive Linux, mais doit gérer lui-même son installation. Il souhaite installer AnkiDraft une fois via pacman puis recevoir les nouvelles versions lors des mises à jour habituelles du système. Plus généralement, la documentation doit permettre de savoir quel fichier est disponible pour chaque architecture et ce qui a réellement été testé.

## Solution proposée

Publier une matrice d’installation distinguant, pour chaque cible, les fichiers de la release, le parcours documenté et le niveau de validation. Sur Arch Linux x86_64, qualifier d’abord un paquet binaire `.pkg.tar.zst` installable localement. Le parcours visé est ensuite un dépôt pacman stable maintenu par le projet. Sa mise en service dépend d’un essai d’installation et de mise à jour signé sur Arch, de la maîtrise de la publication et de la désactivation de l’auto-installation intégrée pour ce paquet.

### Couverture observée

Les fichiers nommés ci-dessous sont listés comme téléchargeables par GitHub. L’inventaire porte sur leurs métadonnées et sur le workflow. Il ne valide ni le contenu des fichiers ni l’exécution de la release. Le workflow actuel prévoit trois smoke tests **avant empaquetage**, sur les runners ci-dessous. Leur résultat pour les fichiers précis de `v1.5.2` reste à établir. [Guide public d’installation](https://ankidraft.app/en/getting-started/installation/) · [Guide Zensical](../installation.md)

| Système et architecture | Fichiers publiés en v1.5.2 | Parcours documenté | Vérification et suite |
| --- | --- | --- | --- |
| macOS arm64 (Apple Silicon) | `AnkiDraft-macos-arm64.dmg`, `ankidraft-macos-arm64.zip` | Glisser l’application du DMG vers Applications. Le ZIP est listé. Le guide public annonce macOS 13+. | Smoke prévu sur `macos-latest`, sur le bundle `.app`. Contrôler Gatekeeper sur le DMG téléchargé et le minimum macOS annoncé. La notarisation du workflow dépend de la configuration Apple. |
| Windows x64 | `ankidraft-windows-x64.zip` | Extraire le ZIP portable et lancer l’exécutable. Le guide annonce Windows 10/11. L’installateur Inno Setup est prévu par le workflow, mais absent de cette release. | Smoke prévu sur `windows-latest` sur l’exécutable autonome. La production de l’installateur Inno Setup et son installation restent à vérifier si ce format doit être distribué. |
| Windows arm64 | Aucun | Aucun parcours natif dédié | Aucun build ni test natif dans la matrice. Qualifier séparément un éventuel portage. |
| Arch Linux x86_64 | `AnkiDraft-x86_64.AppImage`, `ankidraft-linux-x86_64.tar.gz` | Suivre la procédure AppImage du site ou la voie source de Zensical. | Le workflow prévoit un smoke test Linux via Xvfb sur le binaire Nuitka. Sur Arch, qualifier la mise à jour de l’AppImage et le nouveau paquet pacman. |
| Arch Linux ARM aarch64 | Aucun | Aucun parcours binaire dédié | Aucun build ni test ARM dans la matrice. Évaluer les dépendances natives et la distribution sur la cible. |

La release inspectée fournit `checksums.txt` seul. Le téléchargeur de la révision inspectée accepte ce manifeste si l’empreinte SHA-256 correspond. Il vérifie la signature Ed25519 quand elle est publiée. L’ADR 0008 prescrit une politique plus stricte qui exige la signature. [ADR 0008](../adr/0008-signature-ed25519-manifeste-mises-a-jour.md)

### Cibles de compilation et de validation proposées

L’ordre proposé privilégie le besoin Arch déjà signalé, puis la couverture d’une architecture absente. La publication d’une nouvelle cible suppose une résolution des dépendances sur l’architecture native, un lancement graphique du fichier livré et un parcours de mise à jour vérifié.

| Ordre | Système et architecture | Travail proposé et intérêt |
| --- | --- | --- |
| 1 | Arch Linux x86_64 | **Nouveau paquet.** Réutiliser le bundle Nuitka Linux pour livrer le parcours pacman demandé. Compiler sur Arch si l’essai du bundle existant révèle une incompatibilité qui l’exige. |
| 2 | Arch Linux ARM aarch64 | **Premier nouveau binaire Linux.** Qualifier une archive autonome sur une machine Arch Linux ARM avant d’ajouter un format de distribution. Vérifier notamment la compatibilité avec les roues PySide6 verrouillées, qui portent le tag `manylinux_2_39_aarch64`. [Arch Linux ARM](https://archlinuxarm.org/about) |
| 3 | Windows 11 ARM64 | **Build natif à explorer.** Qualifier d’abord le ZIP x64 en émulation si une machine est disponible, puis essayer un build natif sur `windows-11-arm`. PySide6 fournit une roue ARM64 dans le verrou actuel. Le verrou ne contient pas de roue Windows ARM64 pour `faiss-cpu`, une dépendance d’exécution. Résoudre sa disponibilité avant de s’engager sur le build natif. [Runners GitHub](https://docs.github.com/en/actions/reference/runners/github-hosted-runners) |
| En parallèle | Windows 11 x64 et macOS Apple Silicon | **Qualification des formats déjà visés.** Tester le ZIP et rétablir l’installateur Windows x64 si sa distribution est retenue. Tester le DMG téléchargé sur Apple Silicon et vérifier Gatekeeper. |

Avant de publier une seconde architecture sur un même système, rendre la sélection des fichiers explicite par système, architecture et format dans `website/src/lib/release.ts` et dans le mécanisme de mise à jour intégré. Les sélecteurs actuels incluent des préférences x64 et des replis sur l’extension. Tester une release mixte contenant les deux architectures et une release où celle de l’utilisateur est absente.

## Récits utilisateur

1. En tant qu’utilisateur, je veux identifier le téléchargement adapté à mon système et à mon architecture, afin de disposer d’un parcours qui corresponde aux fichiers de la release.
2. En tant qu’utilisateur d’Arch Linux x86_64, je veux installer, mettre à jour et retirer AnkiDraft avec pacman, afin de gérer l’application comme mes autres paquets.
3. En tant qu’utilisateur d’AnkiDraft sur Arch, je veux retrouver mes profils, ma base SQLite et mes médias après la mise à jour ou une réinstallation.
4. En tant que mainteneur, je veux pouvoir qualifier le paquet localement avant de modifier le dépôt stable et m’appuyer sur des preuves reproductibles pour annoncer sa disponibilité.

## Décisions d’implémentation

### Paquet Arch Linux

- Proposer `ankidraft` comme nom de paquet, sous réserve de vérifier l’absence de conflit dans les dépôts Arch utilisés et dans l’AUR. Construire via `makepkg` dans un environnement Arch x86_64 propre, avec un `PKGBUILD` versionné et `arch=('x86_64')`. Utiliser la version applicative pour `pkgver` et incrémenter `pkgrel` pour une correction propre à l’empaquetage. Vérifier l’ordre des versions avec `vercmp`. [PKGBUILD(5)](https://man.archlinux.org/man/PKGBUILD.5) · [makepkg(8)](https://man.archlinux.org/man/makepkg.8.en)
- Réutiliser le répertoire autonome Nuitka que le workflow met dans le `tar.gz`, en y intégrant l’identification du mode pacman avant empaquetage. Conserver son arborescence et ses ressources. Installer le bundle sous `/usr/lib/ankidraft/`, fournir `/usr/bin/ankidraft`, reprendre le lanceur de bureau et l’icône du parcours AppImage en les adaptant à ces chemins et inclure les licences et mentions applicables. Vérifier le lancement depuis le menu et le terminal. Les opérations sur les fichiers applicatifs relèvent de pacman. Les profils et leurs données restent dans le dossier utilisateur de l’application.
- Établir `depends` à partir du bundle final sur Arch. Examiner les liaisons ELF de l’exécutable, des bibliothèques et des plugins, puis vérifier les chargements dynamiques en lançant réellement Qt et QtWebEngine. Les familles à vérifier comprennent `glibc`, `libxkbcommon-x11`, `xcb-util-cursor`, `nss`, `mesa` et les bibliothèques audio. Ces noms sont des candidats. L’essai doit déterminer les paquets Arch exacts, les versions minimales éventuelles et les `optdepends` justifiés. La cible embarque son runtime Python et Qt. L’installation ne doit demander ni Python, ni `uv`, ni compilateur, ni FUSE pour monter une AppImage. Si l’ABI du bundle Linux actuel est incompatible, produire le bundle Nuitka sur un environnement compatible avant de publier.

### Parcours pacman envisagés

| Opération | Paquet local de qualification | Dépôt signé maintenu par le projet |
| --- | --- | --- |
| Obtenir le paquet | Construire avec `makepkg` ou récupérer le fichier et sa signature depuis la publication de qualification. Vérifier l’empreinte publique de la clé et la signature avant installation, avec une politique locale exigeant la signature pour cet essai. | Vérifier une fois l’empreinte publique, importer la clé et lui accorder explicitement confiance dans le trousseau pacman. Ajouter une entrée de dépôt HTTPS au fichier `pacman.conf`. |
| Installer | Sur un Arch à jour, exécuter `sudo pacman -U ./ankidraft-<version>-<pkgrel>-x86_64.pkg.tar.zst`. Les dépendances déclarées peuvent être résolues par les dépôts configurés. | Exécuter `sudo pacman -Syu ankidraft` pour synchroniser, mettre à jour le système et installer le paquet en une transaction. |
| Mettre à jour | Récupérer et vérifier le nouveau fichier, puis répéter `sudo pacman -U` avec son chemin. | Fermer AnkiDraft, lancer la mise à jour habituelle `sudo pacman -Syu`, puis relancer l’application. |
| Désinstaller | `sudo pacman -R ankidraft` retire les fichiers du paquet et conserve les données personnelles. | Même commande. L’utilisateur peut ensuite retirer l’entrée du dépôt s’il ne souhaite plus l’utiliser. |

Une installation locale seule ne reçoit aucune nouvelle version du projet via `pacman -Syu`. Les noms de fichier et le nom de paquet illustrent le contrat proposé. Le dépôt et sa clé restent à mettre en service. [pacman(8)](https://man.archlinux.org/man/pacman.8.en) · [pacman.conf(5)](https://man.archlinux.org/man/pacman.conf.5)

### Mises à jour de l’AppImage sur Arch

L’application recherche les nouvelles versions automatiquement. Le téléchargement démarre quand l’utilisateur le demande dans la boîte de mise à jour. Pour une AppImage compatible avec Arch, le remplacement intégré est prévu si la release propose l’AppImage de la bonne architecture et son empreinte dans le manifeste. Une fois le téléchargement vérifié, l’action d’installation remplace le fichier indiqué par `APPIMAGE` et relance l’application. Le fichier doit être remplaçable par l’utilisateur depuis le dossier de téléchargement. Ce parcours reste à essayer de bout en bout sur Arch. [Variable APPIMAGE](https://docs.appimage.org/packaging-guide/environment-variables.html)

Pour le futur paquet Arch, pacman télécharge et installe les mises à jour lors de `sudo pacman -Syu` après configuration du dépôt. Le paquet installé depuis un fichier local se met à jour avec un nouveau fichier via `pacman -U`.

### Publication et responsabilité des mises à jour

- Ajouter la fabrication et les essais Arch comme étape dédiée à partir d’un bundle de la même version stable. Signer le paquet et la base pacman avec une clé OpenPGP de publication, et générer la base avec `repo-add`. Exiger la signature du paquet et de la base dans la configuration du dépôt. Le trousseau pacman et la signature Ed25519 du manifeste de l’ADR 0008 servent deux mécanismes de vérification distincts. [repo-add(8)](https://man.archlinux.org/man/repo-add.8) · [pacman.conf(5)](https://man.archlinux.org/man/pacman.conf.5)
- Qualifier un hébergement HTTPS qui sert à une URL stable la base `<dépôt>.db`, sa signature et les paquets référencés. Publier chaque paquet signé sous un nom versionné avant d’exposer la base qui le référence. Sérialiser la promotion, vérifier depuis un client qu’index, signature et paquet concordent, et conserver les fichiers de la publication précédente durant la transition. En cas d’échec avant promotion, continuer à servir la version précédente. Tester la reprise de publication et documenter la rotation ou la révocation de la clé. Le choix de l’hébergeur et le responsable de publication restent à valider. La release actuelle offre un point de distribution pour le fichier local, tandis que le workflow Pages existant déploie la documentation. Mesurer la taille du paquet et la rétention avant de retenir un hébergement. Le `tar.gz` Linux de v1.5.2 pèse environ 382 Mo. [Limites des fichiers GitHub Releases](https://docs.github.com/en/repositories/releasing-projects-on-github/about-releases) · [Limites de GitHub Pages](https://docs.github.com/en/pages/getting-started-with-github-pages/github-pages-limits)
- Marquer explicitement le bundle pacman au build. Depuis le démarrage et le contrôle manuel dans les paramètres, afficher que la mise à jour est gérée par pacman et ignorer le cache de la vérification intégrée pour ce mode. Faire refuser l’application d’une mise à jour intégrée à la frontière de `apply_update_and_restart()` même si l’interface est contournée. `auto_updater.py` peut actuellement lancer l’AppImage téléchargée lorsque `APPIMAGE` est absent. L’absence de cette variable ne suffit donc pas à identifier le mode pacman. Vérifier la régression sur les canaux Stable et Nightly existants pour les installations autonomes.
- Mettre à jour `docs/installation.md` et les guides publics FR et EN en alignant les formats annoncés et leur niveau de validation sur les preuves de release. Activer les instructions pour le dépôt seulement après qualification publique.

## Décisions de test

La couture de référence est **le paquet signé tel que livré, installé via pacman dans une VM Arch Linux x86_64 propre**, puis lancé en utilisateur standard. Un essai en conteneur ou `--smoke-test` peut contrôler l’intégrité du bundle. Le test du premier lancement graphique reste nécessaire.

1. Installer le paquet local signé avec `pacman -U`, confirmer sa version et la propriété du lanceur via `pacman -Q` et `pacman -Qo`. Vérifier `ankidraft --smoke-test`, un démarrage et une vue QtWebEngine, en sessions Wayland et X11 journalisées séparément. Consigner versions des paquets, dépendances effectivement chargées, erreurs et contexte de session. Tester aussi le passage d’une AppImage à pacman avec un profil de test existant.
2. Sur un dépôt de qualification contenant deux versions successives et signées, installer N puis mettre à jour vers N+1 avec `pacman -Syu`. Confirmer la version avec pacman et au lancement. Vérifier l’accès aux notes et médias du profil après mise à jour, désinstallation et réinstallation. Vérifier qu’un paquet altéré ou une base mal signée est rejeté et qu’un échec de publication avant promotion laisse N installable.
3. Tester le mode pacman et la régression autonome dans les suites existantes `tests/services/test_auto_updater.py`, `tests/services/test_update_checker.py`, `tests/ui/test_update_dialog.py` et `tests/ui/test_settings_modal.py`, avec requêtes réseau simulées et Qt headless. Vérifier l’absence de lancement de l’AppImage téléchargée dans le mode pacman, y compris si une mise à jour est déjà en cache.
4. Pour chaque future release, comparer les fichiers accessibles aux formats et architectures annoncés. Dater le contrôle et joindre le résultat de l’essai sur le fichier emballé. Classer un écart de texte en correction documentaire, un échec au lancement en compatibilité, et un format ou une architecture absente en travail de distribution.
5. Sur Arch x86_64, lancer une AppImage N depuis un dossier utilisateur et déclencher le téléchargement de N+1 dans l’interface. Confirmer le remplacement au même chemin, la relance de N+1 et l’accès au même profil.

Le parcours dépôt est prêt quand une machine Arch propre accepte la configuration signée, installe N depuis le dépôt, reçoit N+1 par `pacman -Syu`, relance l’application sur le même profil et la désinstalle sans perte de données. Le premier essai local, la liste définitive des dépendances et la publication d’un dépôt de qualification restent à réaliser.

## Hors périmètre

Inscription dans les dépôts officiels d’Arch Linux, publication AUR et canal pacman Nightly. Les nouveaux binaires ARM sont des chantiers distincts du paquet Arch x86_64.
