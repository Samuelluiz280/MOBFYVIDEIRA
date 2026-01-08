import time
import os
import sys
import gc
import json
import random
import psutil
import re
import datetime
import platform

# --- IMPORTAÇÕES DO CHROME ---
from selenium import webdriver
from selenium.webdriver.common.by import By
from selenium.webdriver.common.keys import Keys
from selenium.webdriver.chrome.service import Service
from selenium.webdriver.chrome.options import Options as ChromeOptions
from webdriver_manager.chrome import ChromeDriverManager
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC

# ==============================================================================
# ⚙️ 1. CONFIGURAÇÕES GERAIS E CONSTANTES
# ==============================================================================

URL_DASHBOARD = "https://paineladmin3.azurewebsites.net/mobfy/dashboard"
URL_MAPA = "https://paineladmin3.azurewebsites.net/mobfy/vermapa"
URL_WHATSAPP = "https://web.whatsapp.com"

# ---  CONTROLE DE PERMISSÕES ---
ADMINS_SUPREMOS = ["You", "!Samuel Adm"] 
ADMINS_GERAL = ["You", "!Samuel Adm", "Matheus", "Alisson ADM", "João Adm"]
TODOS_AUTORIZADOS = ADMINS_SUPREMOS + ADMINS_GERAL

# ---  GRUPOS E RELATÓRIOS ---
NOME_GRUPO_AVISOS = "Mobfy Avisos Videira"
NOME_CONTATO_DONO = "!Samuel Adm"
LISTA_CORRIDAS = ["You", "!Samuel Adm", "Matheus", "Alisson ADM"]

# ---  FINANCEIRO ---
TICKET_MEDIO = 15.00

# --- ⏱️ TEMPORIZADORES (Em Minutos) ---
TEMPO_OFFLINE = 3       
TEMPO_FROTA = 15        
TEMPO_CORRIDAS = 30     
TEMPO_HEARTBEAT = 40    
TEMPO_CHECA_COMANDOS = 1
TEMPO_REINICIO_AUTOMATICO = 3  # Horas

# --- 易 INTELIGÊNCIA ---
PORCENTAGEM_CRITICA_OCUPACAO = 60   
TEMPO_COOLDOWN_REFORCO = 30         
QTD_CRITICA_OFFLINE = 16            

# --- ARQUIVOS LOCAIS (ADAPTADO PARA CHROME/LINUX) ---
diretorio_base = os.path.dirname(os.path.abspath(__file__))

# Cria duas pastas de perfil separadas para o Chrome
# Mudei o nome para evitar conflito com as pastas antigas do Firefox
CAMINHO_PERFIL_ZAP = os.path.join(diretorio_base, "sessao_chrome_zap")
CAMINHO_PERFIL_PAINEL = os.path.join(diretorio_base, "sessao_chrome_painel")
ARQUIVO_DADOS = os.path.join(diretorio_base, "dados_dia_chrome.json") # Arquivo de dados separado

# --- VARIÁVEIS DE CONTROLE ---
hora_inicio_bot = time.time()
ultimo_aviso_reforco = 0
MONITORAMENTO_ATIVO = True

# ==============================================================================
#  2. SISTEMA DE PERSISTÊNCIA
# ==============================================================================
def carregar_dados():
    if os.path.exists(ARQUIVO_DADOS):
        try:
            with open(ARQUIVO_DADOS, 'r') as f:
                dados = json.load(f)
                if dados.get('data') == time.strftime('%Y-%m-%d'):
                    return dados
        except: pass
    return {'data': time.strftime('%Y-%m-%d'), 'pico': 0, 'hora_pico': "", 'fechamento_enviado': False, 'faturamento_real': "R$ 0,00"}

def salvar_dados(estatisticas):
    try:
        estatisticas['data'] = time.strftime('%Y-%m-%d')
        with open(ARQUIVO_DADOS, 'w') as f:
            json.dump(estatisticas, f)
    except: pass

estatisticas_dia = carregar_dados()

# ==============================================================================
# ️ 3. FERRAMENTAS DO NAVEGADOR (FABRICA DE DRIVERS - CHROME VERSION)
# ==============================================================================

def criar_driver(perfil_path, headless=True):
    options = ChromeOptions()
    
    # Define o caminho do perfil
    if not os.path.exists(perfil_path):
        os.makedirs(perfil_path)
    options.add_argument(f"--user-data-dir={perfil_path}")

    # --- LÓGICA DE VISIBILIDADE ---
    if headless:
        print(f"👻 Modo Fantasma (Invisível) ativado para: {os.path.basename(perfil_path)}")
        options.add_argument("--headless=new") 
    else:
        print(f"📺 Modo Visual (Janela) ativado para: {os.path.basename(perfil_path)}")
        options.add_argument("--start-maximized") # Abre tela cheia

    # --- LÓGICA DE SISTEMA (WINDOWS vs LINUX) ---
    if platform.system() == "Linux":
        options.add_argument("--no-sandbox")
        options.add_argument("--disable-dev-shm-usage")
        options.add_argument("--disable-gpu")
    
    # Instala e inicializa
    servico = Service(ChromeDriverManager().install())
    return webdriver.Chrome(service=servico, options=options)

def ler_texto_painel(driver, xpath):
    try:
        el = driver.find_element(By.XPATH, xpath)
        return el.text if el.text else el.get_attribute("textContent")
    except: return "0"

# ==============================================================================
#  4. FERRAMENTAS DE WHATSAPP (MOTOR 1)
# ==============================================================================

def enviar_whatsapp_linux(driver, mensagem, destinatario):
    """Envia mensagem com verificação ANTI-LAG no nome do contato"""
    # Lista Recursiva
    if isinstance(destinatario, list):
        print(f" Enviando para lista de {len(destinatario)} pessoas...")
        for pessoa in destinatario:
            enviar_whatsapp_linux(driver, mensagem, pessoa)
        return

    try:
        print(f" Enviando para: {destinatario}...")
        wait = WebDriverWait(driver, 20)
        
        # --- BUSCA BLINDADA (ANTI-LAG) ---
        contato_encontrado = False
        try:
            search_box = wait.until(EC.element_to_be_clickable((By.XPATH, '//div[@contenteditable="true"][@data-tab="3"]')))
            
            # Tenta até 3 vezes escrever o nome corretamente
            for tentativa in range(3):
                search_box.click()
                # 1. Limpa tudo
                search_box.send_keys(Keys.CONTROL + "a"); search_box.send_keys(Keys.BACKSPACE)
                time.sleep(0.5)
                
                # 2. COLA O NOME DE UMA VEZ (Instantâneo)
                # Isso evita que o lag "coma" letras
                driver.execute_script("arguments[0].focus(); document.execCommand('insertText', false, arguments[1]);", search_box, destinatario)
                time.sleep(2.0) # Tempo para o WhatsApp processar
                
                # 3. VERIFICAÇÃO: O que está escrito lá?
                texto_escrito = search_box.text # ou search_box.get_attribute("innerText")
                
                # Se o texto for igual (ou conter o nome), dá Enter
                if destinatario.lower() in texto_escrito.lower():
                    search_box.send_keys(Keys.ENTER)
                    time.sleep(1)
                    contato_encontrado = True
                    break # Sai do loop de tentativas
                else:
                    print(f"⚠️ VPS travou! Escreveu '{texto_escrito}' em vez de '{destinatario}'. Tentando de novo...")
                    time.sleep(1)
            
            if not contato_encontrado:
                print(f"⚠️ Falha crítica: Não consegui digitar o nome '{destinatario}' corretamente.")
                return

        except Exception as e:
            print(f"⚠️ Erro na busca do contato: {e}")
            return

        # --- ENVIO DA MENSAGEM ---
        try:
            xpath_msg = '//footer//div[@contenteditable="true"][@data-tab="10"]'
            try:
                campo = wait.until(EC.element_to_be_clickable((By.XPATH, xpath_msg)))
            except:
                campo = driver.find_element(By.XPATH, '//footer//div[@contenteditable="true"]')
            
            campo.click()
            time.sleep(0.5)

            linhas = mensagem.split('\n')
            for linha in linhas:
                if linha.strip():
                    driver.execute_script(
                        "arguments[0].focus(); document.execCommand('insertText', false, arguments[1]);", 
                        campo, 
                        linha
                    )
                campo.send_keys(Keys.SHIFT + Keys.ENTER)
                time.sleep(0.1)

            time.sleep(0.5) 
            campo.send_keys(Keys.ENTER)
            print(f"✅ Enviado para {destinatario}")
            
        except Exception as e:
            print(f"❌ Erro ao digitar mensagem: {e}")
            
    except Exception as e:
        print(f"❌ Erro Geral Zap: {e}")
        
def enviar_figurinhas_favoritas(driver, quantidade=3):
    print(f"️ [MODO FANTASMA] Enviando {quantidade} figurinhas...")
    wait = WebDriverWait(driver, 10)

    def navegar(xpath):
        try:
            elem = wait.until(EC.element_to_be_clickable((By.XPATH, xpath)))
            elem.click(); return True
        except: return False

    try:
        # Abre Menu Emoji
        user_emoji = '//*[@id="main"]/footer/div[1]/div/span/div/div/div/div[2]/div/span/button/div/div'
        if not navegar(user_emoji):
             try: driver.find_element(By.XPATH, '//div[@title="Dê um toque nos emojis"]').click()
             except: pass
        time.sleep(1)

        # Abre Aba Sticker
        try: driver.find_element(By.XPATH, '//*[contains(@aria-label, "painel de figurinhas")]').click()
        except: pass
        time.sleep(0.5)

        # Abre Favoritos
        try: driver.find_element(By.XPATH, '//*[contains(@aria-label, "favoritas")]').click()
        except: pass
        
        time.sleep(1.5) 

        # Dispara
        xpath_botoes = '//div[@role="gridcell"]//div[@role="button"]'
        botoes = driver.find_elements(By.XPATH, xpath_botoes)
        
        enviadas = 0
        for i, botao in enumerate(botoes):
            if enviadas >= quantidade: break
            try:
                driver.execute_script("""
                    var event = new MouseEvent('click', {
                        'view': window,
                        'bubbles': true,
                        'cancelable': true
                    });
                    arguments[0].dispatchEvent(event);
                """, botao)
                enviadas += 1
                time.sleep(1.5) 
            except: pass

        try: webdriver.ActionChains(driver).send_keys(Keys.ESCAPE).perform()
        except: pass

    except Exception as e:
        print(f"❌ Erro Figurinhas: {e}")
        try: webdriver.ActionChains(driver).send_keys(Keys.ESCAPE).perform()
        except: pass
        
# ==============================================================================
# 里 5. TAREFAS OPERACIONAIS
# ==============================================================================

def obter_uso_sistema():
    try:
        processo = psutil.Process(os.getpid())
        mem_script = processo.memory_info().rss / 1024 / 1024
        mem = psutil.virtual_memory()
        info_vps = f"{mem.used / 1024 / 1024:.0f}MB / {mem.total / 1024 / 1024:.0f}MB ({mem.percent}%)"
        cpu_total = psutil.cpu_percent(interval=None)
        return f"{mem_script:.1f}MB", info_vps, f"{cpu_total}%"
    except: return "?", "?", "?"


def filtrar_dados_offline(texto_bruto):
    if not texto_bruto: return " Dados Carregando..."
    try:
        match_nome = re.search(r'Nome:\s*(.+)', texto_bruto)
        nome = match_nome.group(1).strip() if match_nome else "Motorista"
        
        match_cel = re.search(r'Celular:\s*([0-9\(\)\-\s]+)', texto_bruto, re.IGNORECASE)
        telefone = match_cel.group(1).strip() if match_cel else "Sem nº"

        return f" {nome} \n {telefone}"
    except: return f" Erro Leitura"
    
def tarefa_offline_inteligente(driver_painel, driver_zap):
    """Lê do PAINEL, manda no ZAP"""
    print("\n [OFFLINE] Buscando pinos amarelos...")
    try:
        if URL_MAPA not in driver_painel.current_url:
            driver_painel.get(URL_MAPA)
            time.sleep(5)
        else:
            driver_painel.refresh()
            time.sleep(10)

        amarelos = driver_painel.find_elements(By.CSS_SELECTOR, "img[src*='pin-amarelo.png']")
        qtd_offline = len(amarelos)
        
        if qtd_offline == 0:
            print("✅ [OFFLINE] Rede estável.")
            return

        if qtd_offline >= QTD_CRITICA_OFFLINE:
                    print(f"⚠️ [CRÍTICO] {qtd_offline} offlines!")
                    mensagem = (
                        f"⚠️ AVISO DE INSTABILIDADE DE REDE\n\n"
                        f"O sistema detectou *{qtd_offline} motoristas offline* simultaneamente.\n"
                        f"Possível falha na operadora de telefonia. Recomendamos reiniciar os aparelhos."
                    )
                    enviar_whatsapp_linux(driver_zap, mensagem, NOME_GRUPO_AVISOS)
                    return

        print(f"⚠️ [OFFLINE] {qtd_offline} detectados. Lendo...")
        lista_final = []

        for pino in amarelos[:15]: 
            try:
                driver_painel.execute_script("arguments[0].click();", pino)
                time.sleep(1.5)
                
                try:
                    balao = driver_painel.find_element(By.CLASS_NAME, "gm-style-iw")
                    lista_final.append(filtrar_dados_offline(balao.text))
                except: lista_final.append(" Erro ao ler balão")
                
                try: driver_painel.find_element(By.CLASS_NAME, "gm-ui-hover-effect").click()
                except: driver_painel.find_element(By.TAG_NAME, 'body').click()
                time.sleep(0.5)
            except: continue

        if lista_final:
            texto_zap = "\n".join(lista_final)
            mensagem = (
                f"⚠️ ALERTA: MOTORISTAS OFFLINE - {time.strftime('%H:%M')}\n"
                f" Total Sem Sinal: {qtd_offline}\n\n"
                f"{texto_zap}"
            )
            enviar_whatsapp_linux(driver_zap, mensagem, NOME_GRUPO_AVISOS)

    except Exception as e:
        print(f"❌ Erro Tarefa Offline: {e}")
        
def tarefa_monitorar_frota(driver_painel, driver_zap):
    global ultimo_aviso_reforco, estatisticas_dia
    print("\n [FROTA] Analisando ocupação...")
    
    try:
        if URL_MAPA not in driver_painel.current_url:
            driver_painel.get(URL_MAPA)
            time.sleep(6)

        livres = len(driver_painel.find_elements(By.CSS_SELECTOR, "img[src*='verde']"))
        ocupados = len(driver_painel.find_elements(By.CSS_SELECTOR, "img[src*='vermelho']")) + \
                   len(driver_painel.find_elements(By.CSS_SELECTOR, "img[src*='ocupado']"))
        
        frota_ativa = livres + ocupados
        
        if frota_ativa > estatisticas_dia['pico']:
            estatisticas_dia['pico'] = frota_ativa
            estatisticas_dia['hora_pico'] = time.strftime('%H:%M')
            salvar_dados(estatisticas_dia)

        porc = round((ocupados / frota_ativa) * 100) if frota_ativa > 0 else 0
        
        # Termômetro Técnico
        situacao = "Demanda Baixa" if porc < 40 else "Demanda Moderada" if porc < 75 else "ALTA DEMANDA"

        msg_stats = (
            f"📊 STATUS DA FROTA | {time.strftime('%H:%M')}\n"
            f"━━━━━━━━━━━━━━━━━━\n"
            f"{situacao} - {porc}% de ocupação\n\n"
            f"🟢 Disponíveis: {livres}\n"
            f"🔴 Em Atendimento: {ocupados}\n"
            f"🚗 Total Logado: {frota_ativa}\n"
            f"━━━━━━━━━━━━━━━━━━"
        )
        enviar_whatsapp_linux(driver_zap, msg_stats, NOME_GRUPO_AVISOS)
        time.sleep(2)

        agora = time.time()
        # Avisos de Reforço (Profissionais e Diretos)
        if (porc >= PORCENTAGEM_CRITICA_OCUPACAO) and ((agora - ultimo_aviso_reforco)/60 >= TEMPO_COOLDOWN_REFORCO):
            opcoes_impacto = [
                f"⚠️ AVISO DE DEMANDA: Ocupação da frota em {porc}%. Necessário reforço",
                f"📈  ALTO FLUXO: Solicitações pendentes aumentando.",
                f"🔔 OPORTUNIDADE: Alta demanda de corridas na região. Ocupação crítica."
            ]
            enviar_whatsapp_linux(driver_zap, random.choice(opcoes_impacto), NOME_GRUPO_AVISOS)
            ultimo_aviso_reforco = agora

    except Exception as e: print(f"❌ Erro Frota: {e}")

def tarefa_relatorio_dashboard(driver_painel, driver_zap):
    print("\n [DASHBOARD] Gerando relatório...")
    # 1. Inicializa variáveis para não dar erro se o try falhar
    sol, con, perdidas = 0, 0, 0
    msg = None 

    try:
        driver_painel.get(URL_DASHBOARD)
        time.sleep(8)
        
        # XPaths
        xpath_solicitacoes = "/html/body/div/app/div/div/div[2]/div[2]/div/div[1]/h3" 
        xpath_concluidas = "/html/body/div/app/div/div/div[2]/div[3]/div/div[1]/h3"   
        xpath_faturamento = "/html/body/div/app/div/div/div[2]/div[5]/div[1]/div/div[1]/h3"

        txt_sol = ler_texto_painel(driver_painel, xpath_solicitacoes)
        txt_con = ler_texto_painel(driver_painel, xpath_concluidas)
        txt_fat_real = ler_texto_painel(driver_painel, xpath_faturamento)
        
        # Tratamento de números
        sol = int(re.sub(r'\D', '', txt_sol)) if txt_sol and txt_sol != "0" else 0
        con = int(re.sub(r'\D', '', txt_con)) if txt_con and txt_con != "0" else 0
        perdidas = sol - con
        conversao = round((con / sol) * 100) if sol > 0 else 0
        
        # Salva dados
        estatisticas_dia['faturamento_real'] = txt_fat_real
        estatisticas_dia['pico'] = max(estatisticas_dia.get('pico', 0), 0)
        
        # Cria a mensagem
        msg = (
            f"📈 Relatório de Desempenho VII- {time.strftime('%H:%M')}\n"
            f"📥 Solicitações: {sol}\n"
            f"✅ Finalizadas: {con}\n"
            f"🚫 Não Atendidas: {perdidas}\n"
            f"📊 Taxa de Conversão: {conversao}%"
        )
        
        # 2. Só envia SE a mensagem foi criada com sucesso
        if msg:
            for pessoa in LISTA_CORRIDAS:
                enviar_whatsapp_linux(driver_zap, msg, pessoa)
                time.sleep(2)
            
        return sol, con, perdidas

    except Exception as e:
        print(f"❌ Erro Dashboard: {e}")
        return 0, 0, 0

def tarefa_fechamento(driver_painel, driver_zap):
    global estatisticas_dia
    print(" Iniciando Fechamento...")
    
    # Executa o relatório para pegar dados frescos
    sol, con, perdidas = tarefa_relatorio_dashboard(driver_painel, driver_zap)
    
    msg = None # Inicializa vazio para evitar erro

    try:
        faturamento = estatisticas_dia.get('faturamento_real', 'R$ 0,00')
        pico = estatisticas_dia.get('pico', 0)
        hora_pico = estatisticas_dia.get('hora_pico', '--:--')

        msg = (
            f" FECHAMENTO OFICIAL - {time.strftime('%d/%m/%Y')}\n"
            f"━━━━━━━━━━━━━━━━━━━━\n"
            f" FATURAMENTO TOTAL: {faturamento}\n"
            f"━━━━━━━━━━━━━━━━━━━━\n"
            f"✅ Corridas Concluídas: {con}\n"
            f"❌ Corridas Perdidas: {perdidas}\n"
            f" Total de Chamadas: {sol}\n"
            f"━━━━━━━━━━━━━━━━━━━━\n"
            f" Pico do Dia: {pico} motoristas\n"
            f"⏰ Horário do Pico: {hora_pico}\n"
            f"━━━━━━━━━━━━━━━━━━━━\n"
            f"Status: Dia Encerrado."
        )

        # Só envia se msg existir
        if msg:
            enviar_whatsapp_linux(driver_zap, msg, NOME_CONTATO_DONO)
            
            # Reseta dados para o dia seguinte
            estatisticas_dia = {
                'data': (datetime.datetime.now() + datetime.timedelta(days=1)).strftime('%Y-%m-%d'), 
                'pico': 0, 
                'hora_pico': "", 
                'fechamento_enviado': True,
                'faturamento_real': "R$ 0,00"
            }
            salvar_dados(estatisticas_dia)
            print("✅ Fechamento concluído e dados resetados.")
            
    except Exception as e:
        print(f"❌ Erro ao processar fechamento: {e}")
    
# ==============================================================================
# ‍♂️ 6. TAREFAS DE ADMINISTRAÇÃO E COMANDOS
# ==============================================================================

def checar_comandos(driver_zap, driver_painel):
    """Lê comandos no ZAP com busca segura"""
    global MONITORAMENTO_ATIVO
    try:
        wait = WebDriverWait(driver_zap, 10)
        
        for usuario in TODOS_AUTORIZADOS:
            try:
                # --- BUSCA SEGURA DO ADMIN ---
                search = wait.until(EC.element_to_be_clickable((By.XPATH, '//div[@contenteditable="true"][@data-tab="3"]')))
                
                # Loop de segurança (Mesma lógica do envio)
                achou_admin = False
                for _ in range(3):
                    search.click()
                    search.send_keys(Keys.CONTROL + "a"); search.send_keys(Keys.BACKSPACE)
                    time.sleep(0.5)
                    
                    # Cola o nome
                    driver_zap.execute_script("arguments[0].focus(); document.execCommand('insertText', false, arguments[1]);", search, usuario)
                    time.sleep(1.0)
                    
                    # Verifica
                    if usuario.lower() in search.text.lower():
                        search.send_keys(Keys.ENTER)
                        time.sleep(1)
                        achou_admin = True
                        break
                    time.sleep(0.5)
                
                if not achou_admin: continue # Se não achou, pula pro próximo

                # --- LÊ COMANDOS ---
                msgs = driver_zap.find_elements(By.CSS_SELECTOR, ".message-in, .message-out")
                if not msgs: continue 

                try: txt = msgs[-1].find_element(By.CSS_SELECTOR, "span.selectable-text").text
                except: txt = msgs[-1].text
                
                cmd = txt.lower().strip()
                if not cmd.startswith("!"): continue
                
                print(f"‍♂️ COMANDO DE {usuario}: {cmd}")
                
                if "#ajuda" in cmd:
                    menu = (
                        "🤖 *MENU ROBÔ\n"
                        "━━━━━━━━━━━━━━━━\n"
                        "📊 #status - Relatório Geral\n"
                        "🔥 #pico - Alerta de Demanda\n"
                        "🛑 #parar - Pausar Robô\n"
                        "🚀 #iniciar - Retomar Robô\n"
                        "🔄 #reiniciar - Reiniciar VPS"
                    )
                    enviar_whatsapp_linux(driver_zap, menu, usuario)

                elif "#status" in cmd:
                    enviar_whatsapp_linux(driver_zap, "﫡 Gerando Status...", usuario)
                    tarefa_monitorar_frota(driver_painel, driver_zap)
                    tarefa_relatorio_dashboard(driver_painel, driver_zap)
                    enviar_whatsapp_linux(driver_zap, "✅ Concluído.", usuario)

                elif "#pico" in cmd:
                    enviar_whatsapp_linux(driver_zap, "🔥 Disparando Alerta Manual...", usuario)

                    # Mensagem direta e formal
                    msg_grupo = (
                        " COMUNICADO GERAL\n\n"
                        " AUMENTO SÚBITO NAS CHAMADAS.\n"
                        "Todos os motoristas disponíveis fiquem online para atender as chamadas⚠️"
                    )
                    enviar_whatsapp_linux(driver_zap, msg_grupo, NOME_GRUPO_AVISOS)
                    time.sleep(3) 
                    enviar_figurinhas_favoritas(driver_zap)
                    ultimo_aviso_reforco = time.time()
                    enviar_whatsapp_linux(driver_zap, "✅ Enviado.", usuario)

                elif "#parar" in cmd:
                    MONITORAMENTO_ATIVO = False
                    enviar_whatsapp_linux(driver_zap, "🛑 Monitoramento PAUSADO.", usuario)

                elif "#iniciar" in cmd:
                    MONITORAMENTO_ATIVO = True
                    enviar_whatsapp_linux(driver_zap, "🚀 Monitoramento RETOMADO.", usuario)

                elif "#reiniciar" in cmd:
                    if usuario in ADMINS_SUPREMOS:
                        enviar_whatsapp_linux(driver_zap, "🔄 Reiniciando Sistema...", usuario)
                        time.sleep(3)
                        driver_zap.quit()
                        driver_painel.quit()
                        os.execl(sys.executable, sys.executable, *sys.argv)
                    else:
                        enviar_whatsapp_linux(driver_zap, "⛔ Acesso Negado.", usuario)

                print(f"粒 Limpando comando de {usuario}...")
                time.sleep(3) 
                enviar_whatsapp_linux(driver_zap, ".", usuario)
                
            except Exception as e:
                # Ignora erros de leitura de comando pra não travar o robô
                continue 

    except Exception as e: print(f"❌ Erro Geral Cmd: {e}")

def tarefa_heartbeat(driver_zap):
    uptime = round((time.time() - hora_inicio_bot) / 3600, 1)
    ram_s, ram_v, cpu = obter_uso_sistema()
    status_txt = "ATIVO " if MONITORAMENTO_ATIVO else "EM PAUSA "
    
    msg = (
        f"🤖 STATUS ROBÔ VII\n"
        f"⚙️ {status_txt} | ⏱️ {uptime}h\n"
        f"📉 Técnico:\n"
        f"🐍 Py: {ram_s} |  VPS: {ram_v} | 易 CPU: {cpu}"
    )
    enviar_whatsapp_linux(driver_zap, msg, ADMINS_SUPREMOS)


# ==============================================================================
#  7. LOOP PRINCIPAL (CHROME ENGINE)
# ==============================================================================

if __name__ == "__main__":
    # 0. Definição de Modo (Caso não tenha definido lá em cima)
    try:
        MODO_VISUAL
    except NameError:
        MODO_VISUAL = False # Padrão: Rodar oculto se esquecer de configurar

    # 1. Limpeza Inicial (Adaptado para Chrome)
    print("🧹 Limpando processos antigos do Chrome...")
    try:
        os.system("pkill -f chrome")
        os.system("pkill -f chromedriver")
        # Mata processos zumbis do display virtual se houver
        os.system("pkill -f Xvfb") 
    except: pass
    
    time.sleep(2)

    # 2. Inicia os 2 Motores
    print(f"🚀 Iniciando MOTOR 1 (WhatsApp) - Modo Visual: {MODO_VISUAL}...")
    # Se MODO_VISUAL for True, headless será False (janela aparece)
    driver_zap = criar_driver(CAMINHO_PERFIL_ZAP, headless=False)
    driver_zap.get(URL_WHATSAPP)
    
    print(f"🚀 Iniciando MOTOR 2 (Painel Admin)...")
    # O Painel geralmente pode rodar oculto sempre, mas segue a config para debug
    driver_painel = criar_driver(CAMINHO_PERFIL_PAINEL, headless=False)
    driver_painel.get(URL_DASHBOARD)
    
    print("\n" + "="*50)
    if MODO_VISUAL:
        print("⚠️  MODO CONFIGURAÇÃO: VOCÊ TEM 2 MINUTOS PARA ESCANEAR O QR CODE!")
        print("⚠️  APÓS LOGAR, PARE O ROBÔ, MUDE 'MODO_VISUAL=False' E REINICIE.")
        tempo_espera_login = 120
    else:
        print("✅ MODO PRODUÇÃO (OCULTO): Carregando sessões salvas...")
        tempo_espera_login = 20 # Tempo menor pois já deve estar logado
        
    print("="*50 + "\n")
    time.sleep(tempo_espera_login) 

    # Timers Iniciais
    nxt_off = time.time()
    nxt_frota = time.time()
    nxt_corr = time.time() + 60
    nxt_heart = time.time()
    nxt_cmd = time.time() + 60
    
    print("🤖 MESTRE CHROME v7.0 RODANDO.")

    while True:
        try:
            agora = time.time()
            agora_dt = datetime.datetime.now()

            # 1. COMANDOS
            if agora >= nxt_cmd:
                # Certifique-se que a função checar_comandos está adaptada para Selenium
                checar_comandos(driver_zap, driver_painel)
                nxt_cmd = agora + (TEMPO_CHECA_COMANDOS * 60)

            # 2. TAREFAS
            if MONITORAMENTO_ATIVO:
                
                if agora >= nxt_off:
                    tarefa_offline_inteligente(driver_painel, driver_zap)
                    nxt_off = agora + (TEMPO_OFFLINE * 60)
                    gc.collect()

                if agora >= nxt_frota:
                    tarefa_monitorar_frota(driver_painel, driver_zap)
                    nxt_frota = agora + (TEMPO_FROTA * 60)
                    gc.collect()

                if agora >= nxt_corr:
                    tarefa_relatorio_dashboard(driver_painel, driver_zap)
                    nxt_corr = agora + (TEMPO_CORRIDAS * 60)
                    gc.collect()

                # --- Lógica do Fechamento (00:00) ---
                if agora_dt.hour == 0 and agora_dt.minute == 0 and not estatisticas_dia.get('fechamento_enviado'):
                    tarefa_fechamento(driver_painel, driver_zap)
                    # O 'fechamento_enviado' vira True dentro da função
                
                # Reseta a trava do fechamento (01:00 da manhã)
                if agora_dt.hour == 1: 
                    estatisticas_dia['fechamento_enviado'] = False
            
            # 3. HEARTBEAT
            if agora >= nxt_heart:
                tarefa_heartbeat(driver_zap)
                nxt_heart = agora + (TEMPO_HEARTBEAT * 60)

            # ---------------------------------------------------------
            #  4. REINÍCIO AUTOMÁTICO
            # ---------------------------------------------------------
            tempo_ativo = time.time() - hora_inicio_bot
            if tempo_ativo > (TEMPO_REINICIO_AUTOMATICO * 3600):
                print(f"⏰ Tempo limite de {TEMPO_REINICIO_AUTOMATICO}h atingido. Reiniciando...")
                try: enviar_whatsapp_linux(driver_zap, "♻️ Manutenção Automática (Chrome)...", NOME_CONTATO_DONO)
                except: pass
                
                try: 
                    driver_zap.quit()
                    driver_painel.quit()
                except: pass
                
                # Reinicia o script Python
                os.execl(sys.executable, sys.executable, *sys.argv)
            # ---------------------------------------------------------

            time.sleep(10)
            
        except Exception as e:
            print(f"⚠️ Erro Loop Principal: {e}")
            # Em caso de crash crítico do driver, pode tentar reiniciar aqui
            time.sleep(10)