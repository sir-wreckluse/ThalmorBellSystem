'''
CREATED BY SIRWRECKLUSE, 12/29/26
"A computer can never be held accountable,
therefore a computer must never make a management decision."
'''
import discord
from discord.ext import commands
from discord import app_commands
import asyncio
import json
import os
import time

#config
TOKEN = os.getenv("DISCORD_TOKEN")
admin_id = 973998311075893288
CHANNEL_ID = 1587534137714286715
BOT_ADMIN = {
    1498442733868552202, # ADMIN
    1579281626192547982, # DISCORD HELPER
    1498691763886620923, # EMISSARIES
    1544303373132636223, # HJ
    1544303721159331921 # BATTLEREEVE
}
RING_ROLE_IDS = {
1528144074568110242,    # OFFICERS
    1498692588759421169,    # OOJ
    1498691763886620923    # EMISSARIES
}

BELL_PING_ROLES = {
    1: 1544363941050720266, # MILITARY
    2: 1544363941050720266, # MILITARY
    3: 1498607347893928087  # THALMOR
    }

STATE_FILE = "state.json"

BELL_DURATIONS = {
    1: 15 * 60,
    2: 15 * 60,
    3: 60 * 60,
}

BELL_MESSAGES = {
    1: "🔔 **1 BELL — PATROL PREPARE** \n Mer should ready themselves to depart soon",
    2: "🔔🔔 **2 BELLS — PATROL DEPART** \n Last opportunity for straggling Mer to join the patrol",
    3: "🔔🔔🔔 **3 BELLS — EMERGENCY** \n IMMEDIATE ASSISTANCE REQUESTED OF ALL AVAILABLE MER",
}

#state management
def load_state():
    try:
        with open(STATE_FILE, "r") as file:
            return json.load(file)
    except (FileNotFoundError, json.JSONDecodeError):
        return {
            "panel_message_id": None,
            "active_message_id": None,
            "inactive_message_id": None,
            "active_bell": None,
            "expires_at": None,
        }


state = load_state()

def save_state():
    with open(STATE_FILE, "w") as file:
        json.dump(state, file, indent=4)

#perm check
def has_role(interaction, allowed_roles):
    return any(
        role.id in allowed_roles
        for role in interaction.user.roles
    )

#bot
class ThalmorBellsBot(commands.Bot):

    def __init__(self):
        intents = discord.Intents.default()
        super().__init__(
            command_prefix="!",
            intents=intents
        )

        self.bell_lock = asyncio.Lock()
        self.active_task = None
        self.last_bell_change = 0

    async def setup_hook(self):
        self.add_view(BellPanel(self))
        await self.tree.sync()
        asyncio.create_task(self.restore_active_bell())


    async def get_announcement_channel(self):
        channel = self.get_channel(CHANNEL_ID)

        if channel is None:
            channel = await self.fetch_channel(
                CHANNEL_ID
            )

        return channel

    async def clear_active_bell(self, announce_inactive=True):
        message_id = state.get("active_message_id")

        if message_id:
            try:
                channel = await self.get_announcement_channel()
                message = await channel.fetch_message(int(message_id))
                await message.delete()

            except discord.NotFound:
                pass

            except discord.Forbidden:
                print("ERROR: Bot cannot delete the active bell announcement.")
                return False

            except discord.HTTPException as error:
                print(f"ERROR deleting bell announcement: {error}")
                return False

        state["active_message_id"] = None
        state["active_bell"] = None
        state["expires_at"] = None

        if announce_inactive:
            channel = await self.get_announcement_channel()

            old_inactive_id = state.get("inactive_message_id")

            if old_inactive_id:
                try:
                    old_inactive = await channel.fetch_message(int(old_inactive_id))
                    await old_inactive.delete()
                except discord.NotFound:
                    pass

            inactive_message = await channel.send(
                "🔕 **There are currently no active bells.**"
            )

            state["inactive_message_id"] = inactive_message.id

        save_state()
        return True

    async def restore_active_bell(self):
        await self.wait_until_ready()

        message_id = state.get("active_message_id")
        expires_at = state.get("expires_at")

        if not message_id or not expires_at:
            return

        remaining = expires_at - time.time()

        if remaining <= 0:
            async with self.bell_lock:
                await self.clear_active_bell()
            return

        self.active_task = asyncio.create_task(
            self.expire_bell(message_id, remaining)
        )



    async def expire_bell(self, message_id, duration):
        try:
            await asyncio.sleep(duration)

            async with self.bell_lock:
                if state.get("active_message_id") != message_id:
                    return

                await self.clear_active_bell()

        except asyncio.CancelledError:
            pass

    async def activate_bell(self, interaction, bell_number):
        if not has_role(interaction, RING_ROLE_IDS):
            await interaction.response.send_message(
                "You aren't authorized to ring bells.",
                ephemeral=True
            )
            return

        async with self.bell_lock:
            elapsed = time.monotonic() - self.last_bell_change

            if elapsed < 15:
                remaining = int(15 - elapsed) + 1

                await interaction.response.send_message(
                    f"⏳ Please wait {remaining} seconds before switching bells.",
                    ephemeral=True
                )
                return

            cleared = await self.clear_active_bell()

            if not cleared:
                await interaction.response.send_message(
                    "Unable to replace the active bell. Contact an administrator.",
                    ephemeral=True
                )
                return

            if self.active_task:
                self.active_task.cancel()
                self.active_task = None

            channel = await self.get_announcement_channel()

            inactive_id = state.get("inactive_message_id")

            if inactive_id:
                try:
                    inactive_message = await channel.fetch_message(int(inactive_id))
                    await inactive_message.delete()
                except discord.NotFound:
                    pass
                except discord.HTTPException as error:
                    print(f"ERROR deleting inactive message: {error}")

                state["inactive_message_id"] = None
                save_state()

            duration = BELL_DURATIONS[bell_number]
            role_id = BELL_PING_ROLES[bell_number]

            message = await channel.send(
                f"{BELL_MESSAGES[bell_number]} <@&{role_id}>",
                allowed_mentions=discord.AllowedMentions(roles=True)
            )            

            state["active_message_id"] = message.id
            self.last_bell_change = time.monotonic()
            state["active_bell"] = bell_number
            state["expires_at"] = time.time() + duration
            save_state()

            self.active_task = asyncio.create_task(
                self.expire_bell(message.id, duration)
            )

        await interaction.response.send_message(
            f"Bell {bell_number} activated for {duration // 60} minutes.",
            ephemeral=True
        )

    async def stop_bells(self, interaction):
        if not has_role(interaction, RING_ROLE_IDS):
            await interaction.response.send_message(
                "You aren't authorized to stop bells.",
                ephemeral=True
            )
            return

        async with self.bell_lock:

            if not state.get("active_message_id"):
                await interaction.response.send_message(
                    "There are no active bells.",
                    ephemeral=True
                )
                return

            cleared = await self.clear_active_bell()

            if not cleared:
                await interaction.response.send_message(
                    "Unable to stop the bell. Contact an administrator.",
                    ephemeral=True
                )
                return

            if self.active_task:
                self.active_task.cancel()
                self.active_task = None

        await interaction.response.send_message(
            "🔕 All bells have been stopped.",
            ephemeral=True
        )

bot = ThalmorBellsBot()

#perma button pannel
class BellPanel(discord.ui.View):

    def __init__(self, bot_instance):
        super().__init__(timeout=None)
        self.bot = bot_instance


    @discord.ui.button(
        label="1 Bell",
        style=discord.ButtonStyle.success,
        custom_id="thalmorbells:bell1"
    )
    async def bell_one(self, interaction, button):
        await self.bot.activate_bell(interaction, 1)


    @discord.ui.button(
        label="2 Bells",
        style=discord.ButtonStyle.primary,
        custom_id="thalmorbells:bell2"
    )
    async def bell_two(self, interaction, button):
        await self.bot.activate_bell(interaction, 2)


    @discord.ui.button(
        label="3 Bells",
        style=discord.ButtonStyle.danger,
        custom_id="thalmorbells:bell3"
    )
    async def bell_three(self, interaction, button):
        await self.bot.activate_bell(interaction, 3)


    @discord.ui.button(
        label="STOP BELLS",
        style=discord.ButtonStyle.secondary,
        custom_id="thalmorbells:stop"
    )
    async def stop_button(self, interaction, button):
        await self.bot.stop_bells(interaction)

#admin setup
@bot.tree.command(
    name="setupbells",
    description="Create the permanent City Bells control panel."
)
async def setupbells(interaction: discord.Interaction):

    if not has_role(interaction, BOT_ADMIN):
        await interaction.response.send_message(
            "You aren't authorized to set up the bell panel.",
            ephemeral=True
        )
        return

    channel = await bot.get_announcement_channel()

    existing_id = state.get("panel_message_id")

    if existing_id:
        try:
            await channel.fetch_message(int(existing_id))

            await interaction.response.send_message(
                "The Thalmor Bells control panel already exists.",
                ephemeral=True
            )
            return

        except discord.NotFound:
            state["panel_message_id"] = None
            save_state()

        except discord.Forbidden:
            await interaction.response.send_message(
                "I don't have permission to check the existing panel.",
                ephemeral=True
            )
            return

    panel = await channel.send(
        "**THALMOR BELLS CONTROL PANEL**\n"
        "Press a bell to activate an alert. "
        "Pressing another bell replaces the current alert.\n"
        "Use STOP BELLS to end an alert early.\n"
        f"-# Broken or acting weird? Notify <@{admin_id}> or another administrator.",
        view=BellPanel(bot),
        allowed_mentions=discord.AllowedMentions(users=True)
    )

    state["panel_message_id"] = panel.id
    save_state()

    await interaction.response.send_message(
        "The permanent Thalmor Bells panel has been created.",
        ephemeral=True
    )
    
#start
if not TOKEN:
    raise RuntimeError(
        "DISCORD_TOKEN is missing. Set your bot token first."
    )

bot.run(TOKEN)
