import os, io, asyncio, logging
import discord
from discord import app_commands
from discord.ext import commands

logging.basicConfig(level=logging.INFO)
from ticket_web import config
intents = discord.Intents.default()
intents.message_content = True
bot = commands.Bot(command_prefix='!', intents=intents, allowed_mentions=discord.AllowedMentions.none())
lock = asyncio.Lock()

CATEGORIES = ['General Support','Tool Support','Bug Report','Bot & Killfeed Support','Shop & Economy Support','Feature Request','Nitrado Connection Support']

def staff(i):
    return isinstance(i.user, discord.Member) and (i.user.guild_permissions.administrator or any(str(r.id) == config(i.guild_id)["staff"] for r in i.user.roles))

def record(c):
    if not isinstance(c, discord.TextChannel) or str(c.category_id) != config(c.guild.id)["category"]: return None
    try:
        prefix, owner, state, claim = (c.topic or '').split(':')
        if prefix == 'sf-ticket' and state in ('open','closed'): return int(owner), state, int(claim)
    except (ValueError, TypeError): pass
    return None

def topic(owner,state,claim=0): return f'sf-ticket:{owner}:{state}:{claim}'

async def reply(i,s): await i.followup.send(s, ephemeral=True)

async def transcript(c):
    out = io.BytesIO()
    async for m in c.history(limit=5000, oldest_first=True):
        line = f'{m.created_at.isoformat()} | {m.author} ({m.author.id}): {m.content}\n'
        line += ''.join(f'Attachment: {a.url}\n' for a in m.attachments)
        out.write(line.encode('utf-8'))
    out.seek(0)
    return discord.File(out, filename=f'ticket-{c.id}.txt')

class Controls(discord.ui.View):
    def __init__(self): super().__init__(timeout=None)
    async def interaction_check(self,i):
        if not record(i.channel) or not staff(i):
            await i.response.send_message('Staff only.',ephemeral=True); return False
        return True
    @discord.ui.button(label='Claim',style=discord.ButtonStyle.primary,custom_id='sf:claim')
    async def claim(self,i,b):
        await i.response.defer(ephemeral=True)
        async with lock:
            owner,state,claimed=record(i.channel)
            if state!='open' or claimed: return await reply(i,'Ticket closed or already claimed.')
            await i.channel.edit(topic=topic(owner,state,i.user.id))
            await i.channel.send(f'Claimed by {i.user.mention}.')
            await reply(i,'Claimed.')
    @discord.ui.button(label='Close',style=discord.ButtonStyle.danger,custom_id='sf:close')
    async def close(self,i,b):
        await i.response.defer(ephemeral=True)
        async with lock:
            owner,state,claimed=record(i.channel)
            if state=='closed': return await reply(i,'Already closed.')
            cfg=config(i.guild_id)
            log_id=int(cfg['log'] or 0)
            if not log_id: return await reply(i,'No transcript channel saved. Select a private log channel in the dashboard and save.')
            try:
                log=await i.guild.fetch_channel(log_id)
            except discord.NotFound:
                return await reply(i,'Saved transcript channel no longer exists. Select it again in the dashboard.')
            except discord.Forbidden:
                return await reply(i,'Bot cannot access the transcript channel. Grant View Channel permission.')
            except discord.HTTPException:
                return await reply(i,'Discord channel lookup failed. Try again.')
            if not isinstance(log,discord.TextChannel): return await reply(i,'Transcript destination must be a text channel.')
            if log.permissions_for(i.guild.default_role).view_channel:
                return await reply(i,'Transcript channel is not private: deny View Channel for @everyone.')
            exposed=[r.name for r in i.guild.roles if not r.is_default() and not r.permissions.administrator and str(r.id)!=cfg['staff'] and not (r.is_bot_managed() and r.tags.bot_id==bot.user.id) and log.permissions_for(r).view_channel]
            if exposed: return await reply(i,'Transcript channel is not private. Remove View Channel access for: '+', '.join(exposed)[:1400])
            for target, overwrite in log.overwrites.items():
                if isinstance(target,discord.Member) and target.id!=bot.user.id and not target.guild_permissions.administrator and not any(str(r.id)==cfg['staff'] for r in target.roles) and overwrite.view_channel is True:
                    return await reply(i,'Transcript channel has an unauthorized individual member override. Remove it before closing.')
            perms=log.permissions_for(i.guild.me)
            if not (perms.view_channel and perms.send_messages and perms.attach_files):
                return await reply(i,'Bot needs View Channel, Send Messages and Attach Files in the transcript channel.')
            try:
                await log.send(f'Ticket {i.channel.id} closed by {i.user} (owner {owner}).',file=await transcript(i.channel))
            except discord.HTTPException:
                return await reply(i,'Transcript archive failed. Ticket remains open; check bot permissions and Discord logs.')
            for target in list(i.channel.overwrites):
                if isinstance(target,discord.Member) and target.id!=bot.user.id:
                    await i.channel.set_permissions(target,overwrite=None)
            await i.channel.edit(topic=topic(owner,'closed',claimed))
            await i.channel.send('Ticket closed. Staff may reopen it.')
            await reply(i,'Closed and transcript archived.')
    @discord.ui.button(label='Reopen',style=discord.ButtonStyle.success,custom_id='sf:reopen')
    async def reopen(self,i,b):
        await i.response.defer(ephemeral=True)
        async with lock:
            owner,state,claimed=record(i.channel)
            if state!='closed': return await reply(i,'Already open.')
            if any(record(c) and record(c)[:2]==(owner,'open') for c in i.guild.text_channels): return await reply(i,'Owner already has an open ticket.')
            member=await i.guild.fetch_member(owner)
            await i.channel.set_permissions(member,view_channel=True,send_messages=True,read_message_history=True)
            await i.channel.edit(topic=topic(owner,'open',claimed))
            await reply(i,'Reopened. Additional participants must be added again.')
    @discord.ui.button(label='Transcript',style=discord.ButtonStyle.secondary,custom_id='sf:transcript')
    async def export(self,i,b):
        await i.response.defer(ephemeral=True)
        await i.followup.send(file=await transcript(i.channel),ephemeral=True)

class Panel(discord.ui.View):
    def __init__(self, categories=None):
        super().__init__(timeout=None)
        self.private_picker = categories is not None
        if categories: self.open.options=[discord.SelectOption(label=x) for x in categories]
    @discord.ui.select(placeholder='Select a support category',custom_id='sf:open',options=[discord.SelectOption(label=x) for x in CATEGORIES])
    async def open(self,i,select):
        private = bool(i.message and i.message.flags.ephemeral)
        await i.response.defer(ephemeral=True, thinking=not private)
        async def finish(message):
            if private:
                self.stop() if self.private_picker else None
                await i.edit_original_response(content=message, view=None)
            else:
                await i.edit_original_response(content=message)
            await asyncio.sleep(5)
            try:
                await i.delete_original_response()
            except discord.HTTPException:
                logging.warning('Could not remove ticket response')
        if not i.guild_id or str(i.channel_id)!=config(i.guild_id)["panel"]: return await finish('Wrong server or panel.')
        if select.values[0] not in config(i.guild_id)["categories"]: return await finish('Panel outdated; ask staff to repost.')
        async with lock:
            cfg=config(i.guild_id)
            try:
                channels=await i.guild.fetch_channels()
            except discord.HTTPException:
                return await finish('Could not verify existing tickets. Try again.')
            existing=next((c for c in channels if record(c) and record(c)[:2]==(i.user.id,'open')),None)
            if existing:
                if existing.permissions_for(i.user).view_channel:
                    message=f'Existing ticket: {existing.mention}'
                else:
                    message='You already have an open ticket, but cannot view it. Ask support staff to restore access.'
            else:
                cat=i.guild.get_channel(int(cfg["category"] or 0)); role=i.guild.get_role(int(cfg["staff"] or 0))
                if not isinstance(cat,discord.CategoryChannel) or not role or role.is_default(): return await finish('Ticket configuration missing.')
                access=discord.PermissionOverwrite(view_channel=True,send_messages=True,read_message_history=True,attach_files=True)
                c=await i.guild.create_text_channel(f'ticket-{i.id}',category=cat,topic=topic(i.user.id,'open'),overwrites={i.guild.default_role:discord.PermissionOverwrite(view_channel=False),role:access,i.user:access,i.guild.me:discord.PermissionOverwrite(view_channel=True,send_messages=True,read_message_history=True,manage_channels=True,manage_roles=True,attach_files=True)})
                await c.send(f'{role.mention} | {i.user.mention}',embed=discord.Embed(title='ServerForge Support',description=f'Category: {select.values[0]}\nDescribe your issue. Never share passwords or tokens.',color=0x9254ed),view=Controls(),allowed_mentions=discord.AllowedMentions(roles=[role],users=[i.user]))
                message=f'Ticket created: {c.mention}'
        await finish(message)

class OpenTicket(discord.ui.View):
    def __init__(self): super().__init__(timeout=None)

    @discord.ui.button(label='Open Ticket', emoji='🎫', style=discord.ButtonStyle.primary, custom_id='sf:open-button')
    async def open_ticket(self,i,b):
        if not i.guild_id or str(i.channel_id)!=config(i.guild_id)['panel']:
            return await i.response.send_message('Wrong server or panel.',ephemeral=True)
        categories=config(i.guild_id)['categories']
        if not categories or len(categories)>25:
            return await i.response.send_message('Support categories are not configured.',ephemeral=True)
        view=Panel(categories)
        view.timeout=180
        await i.response.send_message('Choose your support category to open a private ticket.',view=view,ephemeral=True)

@bot.tree.command(name='ticket-panel',description='Post the support panel',)
@app_commands.default_permissions(administrator=True)
async def panel(i:discord.Interaction):
    if not i.guild or not i.user.guild_permissions.administrator or str(i.channel_id)!=config(i.guild_id)["panel"]: return await i.response.send_message('Administrator only, in configured panel channel.',ephemeral=True)
    v=config(i.guild_id)
    await i.channel.send(embed=discord.Embed(title=v['title'],description=v['message'],color=int(v['color'][1:],16)).set_footer(text='Powered by DayZ ServerForge'),view=OpenTicket())
    await i.response.send_message('Panel posted.',ephemeral=True)

@bot.tree.command(name='ticket-member',description='Add or remove a ticket participant',)
async def participant(i:discord.Interaction,member:discord.Member,add:bool):
    await i.response.defer(ephemeral=True)
    async with lock:
        r=record(i.channel)
        if not staff(i) or not r or r[1]!='open' or member.id in (r[0],bot.user.id): return await reply(i,'Not permitted.')
        await i.channel.set_permissions(member,overwrite=discord.PermissionOverwrite(view_channel=True,send_messages=True,read_message_history=True) if add else None)
        await reply(i,'Participant updated.')

@bot.tree.command(name='welcome-panel', description='Post the ServerForge welcome panel in this channel')
@app_commands.default_permissions(administrator=True)
async def welcome_panel(i: discord.Interaction):
    if not i.guild or not i.user.guild_permissions.administrator:
        return await i.response.send_message('Administrator only.', ephemeral=True)
    await i.response.defer(ephemeral=True)
    intro = discord.Embed(title='⚒️ DAYZ SERVERFORGE', description='**BUILD • MANAGE • SURVIVE**\n\n⚡ **WELCOME, SURVIVOR!**\nWelcome to the home of DayZ server owners, developers and survivors.', color=0xA855F7)
    tools = discord.Embed(title='🛠️ SERVERFORGE TOOLS', description='💀 Killfeed\n🛒 Shop System\n⏰ Scheduler\n🗺️ Zone Management\n⚔️ Loadout Generator\n📂 XML Tools\n🪧 Signboard Generator\n📱 QR Code Generator\n🎫 Ticket Bot', color=0x8EDAFF)
    start = discord.Embed(title='🚀 BEGIN YOUR JOURNEY', description='📜 Read the server rules\n🌐 Explore our website\n🎫 Open a support ticket\n💬 Join the community\n\n**Built for server owners, by a server owner.**', color=0xB5FF36)
    start.set_footer(text='Powered by DayZ ServerForge')
    view = discord.ui.View()
    view.add_item(discord.ui.Button(label='Visit ServerForge', emoji='🌐', url='https://dayz-serverforge.onrender.com'))
    await i.channel.send(embeds=[intro, tools, start], view=view)
    await i.followup.send('Welcome panel posted.', ephemeral=True)

@bot.event
async def setup_hook():
    bot.add_view(Panel()); bot.add_view(OpenTicket()); bot.add_view(Controls()); await bot.tree.sync()
# setup_hook is a method, not a dispatched event
bot.setup_hook=setup_hook

@bot.event
async def on_ready(): logging.info('Ticket bot connected as %s',bot.user)

@bot.tree.error
async def error(i,e):
    logging.error('Command failed: %s',type(e).__name__)
    if i.response.is_done(): await reply(i,'Action failed. Check bot permissions and logs.')
    else: await i.response.send_message('Action failed. Check bot permissions and logs.',ephemeral=True)

def run():
    bot.run(os.environ['DISCORD_BOT_TOKEN'])
if __name__=='__main__': run()
