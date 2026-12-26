# calendrier-lnh

Calendrier de la LNH avec les chaînes qui diffusent chaque match, en JSON, pour l'onglet Sports de StreamVault.

- `public/lnh.json` : trois semaines de matchs de la LNH, refait deux fois par jour par GitHub Actions.
- `public/sports.json` : la même chose, plus les grandes ligues (sept jours, avec logos) et les tournois de l'IIHF. C'est le fichier que lit StreamVault.
- `autres_sports.py` : sources des autres sports (ESPN et guides télé canadiens).
- `generer.py` : lit le calendrier public de la LNH et écrit ce fichier.
- `chaines.json` : traduit les codes de diffuseurs de la LNH (RDS, TVAS, TSN2...) en noms de chaînes.
- `streamvault-config.json` : la définition à importer dans StreamVault.

Aucun lien de diffusion, compte ou mot de passe ne se trouve ici.
