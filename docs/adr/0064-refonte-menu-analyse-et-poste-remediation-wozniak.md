# ADR 0064 : Refonte du menu Analyse, portée de paquet partagée et poste de remédiation Wozniak

**Statut :** accepté (cadrage architectural arrêté ; ergonomie visuelle en cours d'arbitrage par maquette)
**Date :** 2026-12-06
**Références :** [ADR 0019](0019-detection-sangsues-tag-anki-et-refactor-linter.md), [ADR 0043](0043-regime-staged-bundles-atomicite-sequentielle-et-overlay-mcp.md), [ADR 0050](0050-parametre-recursive-unifie-requetes-paquet-mcp.md), [ADR 0061](0061-portee-des-audits-et-qualification-des-doublons.md)

## 1. Contexte

L'audit du code de `AnalysisView` (`src/ankidraft/ui/views/analysis_view/view.py`) et de `AIWozniakLinterTab` (`tabs/wozniak_tab.py`, `linter_widgets.py`, `services/ai/linter.py`) a mis en évidence plusieurs dérives structurelles :

1. **Fragmentation du menu Analyse :** les 3 onglets orientés paquets (`Audit & Linter Wozniak`, `Jetons & SRS`, `Fusions & Doublons`) gèrent chacun leur propre sélecteur `DeckSelectWindow` sans état partagé ni inclusion récursive des sous-paquets (en contradiction avec les ADR 0050 et 0061). `Ctrl+Entrée` (`run_primary_action`) force systématiquement l'audit Wozniak quel que soit l'onglet actif, et `refresh_data()` ignore les onglets Wozniak et Jetons/SRS.
2. **Couplage LLM obligatoire et moteur déterministe sous-exploité :** `WozniakLinterEngine.audit_deck()` existe déjà en moteur déterministe local sans LLM (consommé par MCP `audit_deck_wozniak`), mais l'UI impose `LinterWorker` (appels LLM par lots de 50 notes) et ignore les `AuditRecordModel` existants jusqu'à un nouveau scan LLM.
3. **Court-circuitage du Garde-Fou unifié :** `_on_card_applied()` écrit directement via `note.add_version(..., source="Linter AI")` en supposant 5 champs figés (`Recto`, `Verso`, `Champ Annexe Extra`, `Tags`, `NoteType`), alors que `StagedPatchRegistry` (`NoteUpdatePatchApplier` / `NoteSplitPatchApplier`) et `CardSemanticDiffWidget` assurent déjà la fusion sûre des champs, le diff mot-à-mot et le contrôle optimiste de version.
4. **Contrôles obsolètes et heuristiques dupliquées :** le bouton « Consulter l'IA » émet `OpenConsultantRequestedEvent` (désormais sans chat consultant in-app depuis l'ADR 0043), `chk_synthese` est purement décorative, `toggle_cloze` est ignoré par `LinterWorker`, les cartes sangsues (`LeechService`) sont isolées dans `Jetons & SRS`, et trois jeux d'heuristiques Wozniak coexistent (`WozniakLinterEngine`, `MCPToolRegistry.audit_card_wozniak`, `evaluate_wozniak_card`).

## 2. Décisions

Suite aux arbitrages du 2026-12-06 (`/grill-with-docs`) :

1. **Portée de paquet partagée et récursive dans `AnalysisView` :**
   - Un paquet actif partagé (avec option « Tous les paquets » et inclusion récursive des sous-paquets active par défaut conformément aux ADR 0050 et 0061) gouverne les 3 onglets orientés paquets (`Wozniak`, `Jetons & SRS`, `Fusions & Doublons`).
   - L'onglet `Documents` conserve exclusivement sa portée documentaire.
   - `run_primary_action()` (`Ctrl+Entrée`) délègue à l'action primaire contextuelle de l'onglet actif.

2. **Audit hybride local-first dans l'onglet Wozniak :**
   - Dès la sélection du paquet, un diagnostic déterministe local instantané et gratuit (`WozniakLinterEngine` + `LeechService` + cache `AuditRecordModel`) est calculé et affiché sans appel réseau ni clé API.
   - Le moteur déterministe signale les faits mesurés et règles violées sans fabriquer de réécriture fictive (à l'exception d'éventuelles corrections syntaxiques déterministes sûres).
   - Par carte ou par lot, l'utilisateur peut choisir : l'édition directe, une passe LLM optionnelle (génération de propositions ou scission), la scission de carte sangsue, ou l'export/délégation vers un agent externe via MCP.
   - Les contrôles morts hérités (`Consulter l'IA` in-app, case décorative `#synthese`) sont supprimés.

3. **Unification des mutations sur le Garde-Fou (`StagedPatchRegistry` / `StagedBundle`) :**
   - Toute proposition de correction ou de scission transite par `StagedPatchRegistry` / `StagedBundleModel` (préservation des champs arbitraires du Type de note, verrou optimiste de version, diff mot-à-mot via `CardSemanticDiffWidget`).
   - Les patchs en attente sont inspectables, éditables et applicables soit directement depuis le poste de remédiation Wozniak (via les mêmes stratégies d'application `StagedPatchRegistry`), soit depuis le Garde-Fou MCP.

4. **Spécialisation inter-onglets & Passerelles :**
   - **Wozniak (Poste de remédiation) :** regroupe l'audit Wozniak (Atomicité, Cloze/Univoque, KaTeX, Interférences) et le **traitement complet des cartes sangsues** rapatrié depuis `Jetons & SRS`.
   - **Jetons & SRS :** se concentre sur les métriques financières, la maturité et la courbe FSRS, avec un simple indicateur KPI cliquable (*« X sangsues → Traiter dans Wozniak »*).
   - **Fusions & Doublons :** se spécialise sur la déduplication/fusion et qualifie distinctement les *« ambiguïtés à reformuler »* (ADR 0061) avec un bouton de renvoi direct vers Wozniak pour désambiguïsation.

5. **Assainissement du contrat de données et des détecteurs :**
   - Unifier les détecteurs déterministes entre l'UI, `MCPToolRegistry` (`audit_deck_wozniak`, `audit_card_wozniak`) et `resolve_audit_front` (support multi-champs agnostique au Type de note).
   - Respecter `LinterRuleModel.is_active` et `toggle_cloze` aussi bien côté scan déterministe que dans `LinterWorker`.
   - Respecter `AuditRecordModel` pour masquer les notes déjà validées ou marquées *Ignorer (Faux positif)* sur leur version active (avec filtre « Afficher les ignorées » et migration de granularité par règle/catégorie si nécessaire).

## 3. Points restant à trancher visuellement par maquette

Les deux choix ergonomiques suivants sont soumis à comparaison visuelle via variantes dans `maquette_all` (`apps/ankidraft/ankidraft_obsidian`) avant rédaction de la spécification technique (`/to-spec`) :

- **Q5 — Agencement du poste de remédiation Wozniak :** Maître-Détail avec barre KPI + `CardSemanticDiffWidget` vs Fiches accordéon vs Table + dialogue modal.
- **Q6 — Emplacement du sélecteur de paquet partagé dans `AnalysisView` :** barre d'en-tête `IdePanel` (`add_header_widget`) vs bandeau supérieur permanent vs sélecteurs synchronisés par onglet.
