import asyncio
import math
import os
from datetime import date, datetime, timezone
from typing import Optional

import discord
from discord.ext import commands
from dotenv import load_dotenv

"""Partie 1: Mise en place et commandes de base"""
# Charger les variables d'environnement
load_dotenv()
TOKEN = os.getenv("DISCORD_TOKEN")

# Initialisation des intents
intents = discord.Intents.default()
intents.messages = True
intents.members = True
intents.reactions = True
intents.message_content = True  # Obligatoire pour les commandes prefixees.

# Creation du bot
bot = commands.Bot(command_prefix="!", intents=intents)

"""Partie 2: Gestion d'un systeme de points"""
# Stockage en memoire vive (aucune persistence).
scores: dict[int, int] = {}
dons_du_jour: dict[int, tuple[date, int]] = {}

"""Partie 3: Moderation des evenements"""
# Anti-spam: historique par utilisateur dans une fenetre glissante.
timestamps_messages: dict[int, list[tuple[float, discord.Message]]] = {}


def _utc_today() -> date:
    return datetime.now(timezone.utc).date()


def _get_points(user_id: int) -> int:
    return scores.get(user_id, 0)


def _get_don_total_today(user_id: int) -> int:
    today = _utc_today()
    current = dons_du_jour.get(user_id)
    if current is None or current[0] != today:
        dons_du_jour[user_id] = (today, 0)
        return 0
    return current[1]


def _set_don_total_today(user_id: int, amount: int) -> None:
    dons_du_jour[user_id] = (_utc_today(), amount)


@bot.event
async def on_ready():
    print(f"Bot connecte en tant que {bot.user}")


# COMMANDE !ping
@bot.command()
async def ping(ctx: commands.Context):
    latence = round(bot.latency * 1000)
    await ctx.send(f"Pong ! Latence : {latence} ms")


# COMMANDE !bonjour <prenom>
@bot.command()
async def bonjour(ctx: commands.Context, prenom: str):
    await ctx.send(f"Bonjour {prenom}")


# COMMANDE !aide
@bot.command(name="aide")
async def aide(ctx: commands.Context):
    embed = discord.Embed(
        title="Liste des commandes",
        description="Voici les commandes disponibles :",
        color=discord.Color.blue(),
    )

    embed.add_field(name="!ping", value="Affiche la latence du bot en ms.", inline=False)
    embed.add_field(name="!bonjour <prenom>", value="Souhaite bonjour.", inline=False)
    embed.add_field(name="!serveur", value="Affiche les informations du serveur.", inline=False)
    embed.add_field(name="!points [@membre]", value="Affiche les points du membre.", inline=False)
    embed.add_field(name="!donner @membre <montant>", value="Donne des points.", inline=False)
    embed.add_field(name="!top", value="Affiche le top 5 des points.", inline=False)
    embed.add_field(name="!mute @membre <duree_en_minute>", value="Mute temporairement un membre.", inline=False)
    embed.add_field(name="!aide", value="Affiche cette liste de commandes.", inline=False)
    embed.set_footer(text=f"Demande par {ctx.author}")

    await ctx.send(embed=embed)


# COMMANDE !serveur
@bot.command()
async def serveur(ctx: commands.Context):
    guild = ctx.guild
    if guild is None:
        await ctx.send("Cette commande doit etre utilisee dans un serveur.")
        return

    nom = guild.name
    membres = guild.member_count
    date_creation = guild.created_at.strftime("%d/%m/%Y")

    await ctx.send(
        f"Nom du serveur : {nom}\n"
        f"Nombre de membres : {membres}\n"
        f"Cree le : {date_creation}"
    )


@bot.command(name="points")
async def points(ctx: commands.Context, membre: Optional[discord.Member] = None):
    cible = membre or ctx.author
    points_cible = _get_points(cible.id)
    await ctx.send(f"{cible.mention} a {points_cible} points.")


@bot.command(name="donner")
async def donner(ctx: commands.Context, destinataire: discord.Member, montant: int):
    expediteur_id = ctx.author.id
    destinataire_id = destinataire.id
    solde_expediteur = _get_points(expediteur_id)

    # R1: Validation du montant.
    if montant <= 0:
        await ctx.send("Montant invalide: le montant doit etre strictement superieur a 0.")
        return

    if destinataire_id == expediteur_id:
        await ctx.send("Vous ne pouvez pas vous donner des points a vous-meme.")
        return

    # R4: Limite journaliere UTC de 200 points donnes.
    deja_donnes = _get_don_total_today(expediteur_id)
    if deja_donnes + montant > 200:
        restant = max(0, 200 - deja_donnes)
        await ctx.send(
            f"Limite journaliere depassee. Vous pouvez encore donner {restant} points aujourd'hui (UTC)."
        )
        return

    # R2: Verification du solde.
    if solde_expediteur < montant:
        await ctx.send(f"Solde insuffisant. Vous avez {solde_expediteur} points.")
        return

    # R3: Bonus de generosite.
    bonus_applique = montant > (solde_expediteur * 0.5)
    montant_recu = math.floor(montant * 1.5) if bonus_applique else montant

    # Mise a jour des soldes et compteur journalier.
    scores[expediteur_id] = solde_expediteur - montant
    scores[destinataire_id] = _get_points(destinataire_id) + montant_recu
    _set_don_total_today(expediteur_id, deja_donnes + montant)

    if bonus_applique:
        await ctx.send(
            f"{ctx.author.mention} a donne {montant} points a {destinataire.mention}. "
            f"Bonus de generosite applique: {montant_recu} points recus."
        )
        return

    await ctx.send(
        f"{ctx.author.mention} a donne {montant} points a {destinataire.mention}. "
        f"{destinataire.mention} recoit {montant_recu} points."
    )


@bot.command(name="top")
async def top(ctx: commands.Context):
    # Exclure les utilisateurs a 0 point.
    classement = [(user_id, pts) for user_id, pts in scores.items() if pts > 0]

    # Tri: points desc, puis id discord asc en cas d'egalite.
    classement.sort(key=lambda item: (-item[1], item[0]))
    top_5 = classement[:5]

    embed = discord.Embed(
        title="Classement des points",
        color=discord.Color.gold(),
    )

    if not top_5:
        embed.description = "Aucun membre n'a de points pour le moment."
        await ctx.send(embed=embed)
        return

    lignes: list[str] = []
    for position, (user_id, pts) in enumerate(top_5, start=1):
        lignes.append(f"**{position}.** <@{user_id}> - **{pts}** points")

    embed.description = "\n".join(lignes)
    embed.set_footer(text="Top 5 (0 point exclu)")
    await ctx.send(embed=embed)


@bot.command(name="mute")
async def mute(ctx: commands.Context, membre: discord.Member, duree_en_minute: int):
    if ctx.guild is None:
        await ctx.send("Cette commande doit etre utilisee dans un serveur.")
        return

    if not ctx.author.guild_permissions.manage_messages:
        await ctx.send("Vous n'avez pas la permission necessaire")
        return

    if duree_en_minute <= 0:
        await ctx.send("Duree invalide: la duree doit etre superieure a 0 minute.")
        return

    role_muet = discord.utils.get(ctx.guild.roles, name="muet")
    if role_muet is None:
        role_muet = await ctx.guild.create_role(name="muet", reason="Role mute automatique")
        for channel in ctx.guild.channels:
            overwrite = channel.overwrites_for(role_muet)
            overwrite.send_messages = False
            overwrite.add_reactions = False
            try:
                await channel.set_permissions(role_muet, overwrite=overwrite)
            except discord.Forbidden:
                # Certaines permissions peuvent etre inaccessibles selon les droits du bot.
                pass

    try:
        await membre.add_roles(role_muet, reason=f"Mute de {duree_en_minute} minute(s)")
    except discord.Forbidden:
        await ctx.send("Impossible de mute ce membre (hierarchie/permissions insuffisantes).")
        return

    await ctx.send(f"{membre.mention} a ete mute pour {duree_en_minute} minute(s).")

    await asyncio.sleep(duree_en_minute * 60)

    # On retire le role automatiquement a la fin de la duree.
    if role_muet in membre.roles:
        try:
            await membre.remove_roles(role_muet, reason="Fin du mute ")
            await ctx.send(f"{membre.mention} n'est plus mute.")
        except discord.Forbidden:
            pass


@bot.event
async def on_member_join(member: discord.Member):
    scores[member.id] = _get_points(member.id) + 10

    if member.guild is None:
        return

    channel_bienvenu = discord.utils.get(member.guild.text_channels, name="bienvenu")
    if channel_bienvenu is None:
        print(
            f"[on_member_join] Canal #bienvenu introuvable sur "
            f"le serveur {member.guild.name} ({member.guild.id})"
        )
        return

    await channel_bienvenu.send(
        f"Bienvenue {member.mention} ! Tu recois 10 points de depart."
    )


@bot.event
async def on_message(message: discord.Message):
    if message.author.bot:
        return

    user_id = message.author.id
    now_ts = datetime.now(timezone.utc).timestamp()
    window_seconds = 10
    seuil = 5

    history = timestamps_messages.get(user_id, [])
    history = [(ts, msg) for ts, msg in history if now_ts - ts <= window_seconds]
    history.append((now_ts, message))
    timestamps_messages[user_id] = history

    if len(history) >= seuil:
        # Les "exces" demarrent au 5eme message dans la fenetre de 10 secondes.
        exces = history[seuil - 1 :]
        for _, msg in exces:
            try:
                await msg.delete()
            except (discord.Forbidden, discord.NotFound):
                pass

        try:
            await message.channel.send(
                f"Attention {message.author.mention}, ⚠️vous envoyeer des messages trop rapidement !"
            )
        except discord.Forbidden:
            pass

        # Reinitialisation apres avertissement.
        timestamps_messages[user_id] = []

    await bot.process_commands(message)


# Lancer le bot
bot.run(TOKEN)
