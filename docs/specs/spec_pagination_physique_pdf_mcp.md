# Spécification — Pagination physique des PDF exposée au MCP

## Problématique (Problem Statement)

Les outils MCP peuvent présenter `DocumentModel.total_pages = 1` pour un PDF de plusieurs dizaines ou centaines de pages. Cette valeur est actuellement initialisée à 1 et les points d'entrée d'import ne la renseignent pas systématiquement. Le nombre maximal de `DocumentChunkModel.page_number` ne permet pas de retrouver la pagination physique : les pages vides ou sans texte extractible n'engendrent aucun fragment, et certaines plages peuvent être exclues du périmètre documentaire.

Un agent externe ne peut donc ni connaître la longueur réelle d'un PDF ni distinguer les pages sans fragment des pages absentes de l'index. Pour auditer les formules et les figures, il doit retrouver le média original et effectuer lui-même des opérations hors du contrat MCP.

## Solution proposée

Conserver `DocumentModel.total_pages` comme nombre de pages physiques pour les PDF et le renseigner à l'import depuis le fichier PDF original. Centraliser cette métadonnée de manière à couvrir les imports UI et MCP. Pour les documents PDF déjà présents, fournir un diagnostic à partir du média original archivé, sans prendre le maximum des pages des chunks pour une pagination certaine.

Ajouter au registre MCP deux lectures en lecture seule :

1. Un inventaire paginé par `document_id`, limité aux documents de type PDF, qui expose la pagination physique, la plage couverte par les fragments et la présence de fragments par page.
2. Une lecture d'une page physique par `document_id` et numéro de page, qui retourne le texte extrait de la page, même si aucun chunk n'existe pour elle. La réponse identifie également le document, la page demandée et l'état de disponibilité de l'original.

Les réponses distinguent au minimum les états `available`, `original_missing`, `pagination_unknown` et `source_unreadable`. Une valeur de pagination inconnue n'est jamais présentée comme `1`. Les deux outils ciblent l'identifiant de document du profil actif ; ils ne prennent aucun chemin de fichier fourni par l'agent et ne modifient ni le document, ni ses fragments, ni son index RAG.

## User Stories (Extensives)

1. En tant qu'agent MCP qui audite un PDF, je veux obtenir le nombre de pages physiques, afin de connaître l'étendue réelle de la source.
2. En tant qu'agent MCP, je veux savoir quelles pages possèdent des fragments et quelles pages en sont dépourvues, afin de distinguer une page vide ou non indexée d'une page inexistante.
3. En tant qu'agent MCP, je veux demander le texte extrait d'une page physique précise par l'identifiant du document, afin d'inspecter son contenu sans retrouver manuellement le média original.
4. En tant qu'utilisateur qui importe un PDF depuis l'interface ou via l'ingestion MCP, je veux que le nombre physique de pages soit enregistré, afin que les outils et vues documentaires disposent d'une valeur cohérente.
5. En tant qu'agent consultant un ancien PDF, je veux recevoir un état explicite si l'original manque, est illisible ou si sa pagination ne peut pas être déterminée, afin de ne pas confondre une donnée absente avec un PDF d'une page.

## Décisions d'Implémentation

### Modèle et calcul de pagination

- Réutiliser `DocumentModel.total_pages`, sans ajouter de colonne ni de migration. La valeur désigne le nombre physique de pages pour un PDF dont l'original a été lu avec succès.
- Extraire le décompte depuis le PDF original, avec un service partagé appelé par les parcours UI et MCP. Le décompte doit inclure les pages vides et ne dépend pas de la présence de texte extractible.
- Ne pas déduire une pagination physique de `MAX(DocumentChunkModel.page_number)`. Cette valeur peut seulement contribuer à l'inventaire des pages représentées par des fragments.
- Pour les anciens documents, recalculer la pagination à la demande depuis `DocumentModel.original_media` si le fichier archivé est encore disponible. La lecture diagnostique ne persiste pas silencieusement une réparation en base.
- Si l'original est manquant, inaccessible ou invalide, conserver une pagination inconnue dans la réponse MCP. Le code historique `1` ne constitue pas une preuve de pagination.

### Contrat MCP

- Ajouter deux outils au `MCPToolRegistry`, avec wrappers dans `mcp_server.py` et descriptions/schémas dans le catalogue MCP :
  - `get_pdf_page_inventory(document_id: int, limit: int = 100, offset: int = 0)` : résumé et couverture des pages physiques par fragments.
  - `get_pdf_page(document_id: int, page_number: int)` : extrait textuel de la page physique demandée.
- L'inventaire expose `document_id`, `title`, `file_type`, `pagination_status`, `physical_page_count`, `chunk_page_range`, `pages_with_chunks`, `pages_without_chunks` et, si nécessaire, les numéros de pages de chunks hors plage physique comme anomalie de données. Les entrées détaillées par page respectent `limit`/`offset` ; les métadonnées indiquent le nombre total d'entrées et si une page suivante existe.
- La lecture d'une page expose `document_id`, `page_number`, `physical_page_count`, `pagination_status`, `has_chunks` et `extracted_text`. Si aucun texte n'est extractible, retourner une chaîne vide et un indicateur explicite plutôt qu'une erreur assimilable à une page inexistante.
- Rejeter avec une réponse structurée les identifiants absents, documents non PDF et numéros de page inférieurs à 1 ou supérieurs au total connu. Lorsque le total est inconnu, la réponse conserve cet état ; elle ne fabrique pas une borne.
- Les outils sont strictement en lecture seule. Ils ne créent pas de patch staged et n'appellent pas `_notify_mcp_mutation` (cohérent avec le régime lecture/écriture d'ADR 0043).
- Ne pas retourner de chemin de fichier local ni injecter le binaire du PDF dans une réponse textuelle MCP. La lecture de page retourne le texte extrait ; le rendu visuel des pages n'est pas ajouté dans cette évolution.

### Points d'intégration

- `DocumentParser` ou un service de parsing PDF partagé fournit le décompte physique sans perdre les pages vides.
- `DocumentRepository.save_imported_document` accepte et persiste le décompte calculé ; tous ses appelants d'import PDF doivent transmettre la valeur lorsqu'elle est disponible.
- Le parcours d'import UI (`DocumentsView._persist_imported_document`) et l'ingestion MCP (`ingest_authority_source`) utilisent la même logique. Une indisponibilité du décompte doit rester explicite et ne pas bloquer l'import du contenu déjà extrait.
- Le registre MCP complète le calcul ponctuel des anciens PDF par une comparaison avec les pages présentes dans `DocumentChunkModel`.
- Le catalogue des outils MCP est mis à jour pour rendre les nouveaux outils découvrables et documenter leur statut de lecture seule.

## Décisions de Test

- Tester le service de décompte sur un PDF de 21 pages dont la dernière page est vide : le résultat physique reste 21 même si la dernière page ne produit aucun fragment.
- Tester que les parcours d'import UI et MCP transmettent le même décompte au dépôt pour un PDF représentatif.
- Tester l'inventaire MCP avec pages fragmentées, pages sans fragment, fragments hors plage, pagination inconnue et original absent.
- Tester la lecture MCP d'une page avec texte, d'une page vide/sans texte, d'un numéro hors limites, d'un document absent et d'un document non PDF.
- Tester le diagnostic d'un PDF ancien en comparant l'original archivé et les chunks, sans persistance de mutation.
- Préserver les tests existants des albums et vérifier qu'aucun document non PDF n'est interprété comme un PDF paginé.
- S'appuyer sur `tests/ai/test_mcp_document_tools.py` pour les contrats du registre et sur les tests existants du parsing et de l'import documentaire pour la pagination physique. Tous les accès PDF/MCP restent locaux et déterministes.

## Hors Périmètre (Out of Scope)

- Rendre une page PDF en image ou transmettre une référence de rendu à l'agent. Cette spécification retourne le texte extrait ; un rendu visuel devra faire l'objet d'un contrat séparé.
- Modifier les outils MCP des albums ou confondre les planches `DocumentPageModel` avec les pages physiques d'un PDF.
- Reconstituer la pagination de documents dont l'original n'est plus disponible à partir des seuls chunks.
- Modifier le calcul de couverture, les règles d'exclusion/neutralisation ADR 0010, le découpage RAG ou les plages de délimitation.
- Ajouter un outil d'ingestion ou de mutation documentaire : l'ingestion existante reste distincte des lectures MCP.

## Revue contradictoire de spécification

| Point critiqué | Risque | Correction retenue |
|---|---|---|
| Confondre `MAX(page_number)` avec le total physique | Les pages vides et les pages sans texte disparaissent du comptage. | Mesurer depuis l'original ; exposer séparément les pages avec et sans chunks. |
| Réparer silencieusement les documents historiques pendant une lecture | Une consultation MCP deviendrait une mutation cachée et contournerait la séparation lecture/écriture d'ADR 0043. | Calcul diagnostique à la demande, sans persistance. |
| Exposer un chemin local ou une réponse binaire pour visualiser une page | Le chemin dépendrait du poste et l'image pourrait dépasser les limites usuelles de réponse MCP. | Retourner uniquement le texte extrait dans cette évolution ; contrat de rendu hors périmètre. |
| Faire échouer l'import si le décompte est indisponible | Un défaut du lecteur de métadonnées pourrait bloquer une extraction de contenu réussie. | Persister la valeur lorsqu'elle est déterminée ; autrement préserver explicitement l'état inconnu et permettre l'import. |

**Verdict : accepter avec réserves.** Le contrat de pagination et de lecture textuelle est spécifié. L'accès à un rendu visuel reste une capacité distincte, volontairement exclue ; les consommateurs qui exigent une vérification d'images devront demander ce complément dans une spécification dédiée.
