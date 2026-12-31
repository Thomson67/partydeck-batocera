# Windows Party 1.6.1

## Français

**Manettes.** Dans la 1.6.0, une vibration pouvait figer toute la manette sur le dernier appui lorsque le service de raccourcis de Batocera était indisponible. Le correctif conserve les vibrations et permet de quitter avec **HK + START**. Aucun réglage à changer.

**Salons FH2.** Dans **PartyDeck Online → Créer un salon** ou dans **En ligne → Options** du configurateur, choisissez **Nom du salon**. Saisissez jusqu’à 32 caractères, puis validez avec **START/Options**. Un champ vide rétablit le nom automatique.

- PartyDeck Online mémorise le nom au lancement. Votre pseudo reste inchangé.
- Les invités voient le nom dans les deux listes de salons, même avec un mot de passe. L’adresse reste visible dans le détail pour distinguer les salons du même nom.

### Mise à jour

Fermez le jeu et le configurateur sur chaque PC. Pour installer la stable ou revenir de `test/fh2` à `main`, exécutez la commande suivante sur chaque Batocera, puis redémarrez EmulationStation. Vos profils et sauvegardes sont conservés.

```bash
curl -fsSL https://raw.githubusercontent.com/Thomson67/partydeck-batocera/main/install.sh | bash
```

[Guide FH2 et Online](https://github.com/Thomson67/partydeck-batocera/blob/v1.6.1/docs/FH2.md) · [Nouveautés de la 1.6.0](https://github.com/Thomson67/partydeck-batocera/releases/tag/v1.6.0)

## English

**Controllers.** In 1.6.0, rumble could freeze the controller on the last input when Batocera’s hotkey service was unavailable. The fix keeps rumble working and lets you exit with **HK + START**. No settings changes are needed.

**FH2 lobbies.** Select **Lobby name** in **PartyDeck Online → Create a lobby** or **Online → Options** in the configurator. Enter up to 32 characters and press **START/Options** to confirm. Leave the field blank to restore the automatic name.

- PartyDeck Online remembers the lobby name at launch. Your nickname stays the same.
- Guests see the name in both lobby lists, even when a password is required. The details still show the address so guests can tell lobbies with the same name apart.

### Update

Close the game and configurator on each PC. To install the stable release or switch from `test/fh2` to `main`, run the following command on each Batocera PC, then restart EmulationStation. Your profiles and saves are preserved.

```bash
curl -fsSL https://raw.githubusercontent.com/Thomson67/partydeck-batocera/main/install.sh | bash
```

[FH2 and Online guide](https://github.com/Thomson67/partydeck-batocera/blob/v1.6.1/docs/FH2.md#english) · [What’s new in 1.6.0](https://github.com/Thomson67/partydeck-batocera/releases/tag/v1.6.0)
