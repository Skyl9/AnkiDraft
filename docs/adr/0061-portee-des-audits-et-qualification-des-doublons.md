# ADR 0061 — Portée des audits de paquet et qualification des doublons

**Statut** — Accepté le 30 novembre 2026.

## Contexte

Un paquet peut contenir l’essentiel de ses cartes dans ses descendants. La [convention des requêtes récursives](0050-parametre-recursive-unifie-requetes-paquet-mcp.md) définit comment les inclure. La recherche de doublons compare actuellement jusqu’à 80 notes. Un résultat vide peut donc correspondre à une exploration partielle.

## Décisions

- Calculer les statistiques sur tout le périmètre demandé. En mode récursif, inclure le paquet et sa descendance.
- Autoriser une recherche de doublons partielle. Le résultat indique le nombre de notes examinées et le nombre total de notes distinctes du périmètre, y compris quand aucune paire n’est signalée.
- Réserver la suggestion de fusion aux paires dont la question et la réponse concordent. Deux rectos équivalents associés à des réponses divergentes appellent une alerte « ambiguïté à reformuler ».
- Préserver les distinctions qui changent le sens de la question, comme l’indice d’une norme mathématique. Une forte ressemblance de surface ne suffit pas à qualifier la paire.

## Exemples de validation

- Pour 80 notes examinées parmi 3 200, afficher « Aucun doublon détecté parmi les 80 notes examinées sur 3 200 » lorsque la recherche ne trouve aucune paire.
- Deux cartes « Quelle est la capitale ? » avec les réponses « Paris » et « Rome » donnent lieu à une suggestion de reformulation.
- Deux questions portant respectivement sur la norme 1 et la norme 2 restent distinctes lorsque cet indice change la notion demandée.
