#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Interface visual local do Biblio Preparador."""

from __future__ import annotations

import argparse
import cgi
import hashlib
import json
import mimetypes
import os
import pathlib
import re
import shutil
import socket
import subprocess
import sys
import threading
import tempfile
import urllib.parse
import urllib.request
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import biblio_app_service as svc
import consultar_claude
import via_expressa_envio as expressa
import via_expressa_limpeza as limpeza

PORTA_PADRAO = 65087
APP_ID = "biblio-preparador-visual"
_BASE_MOTOR = pathlib.Path(__file__).resolve().parent
# Capturado na inicialização: não confundir arquivos novos no disco com
# módulos antigos que continuam em memória no servidor.
VERSAO_MOTOR = hashlib.sha256(b''.join(
    (_BASE_MOTOR / nome).read_bytes() for nome in
    ('biblio_app_visual.py', 'preparar-livros.py', 'biblioteca-local.py',
     'enviar-livro-api.py', 'consultar_apple.py', 'piloto-apple-bibliografia.swift',
     'revisao-visual.py', 'validacao_bibliografica.py', 'consultar_claude.py',
     'biblio_app_service.py', 'via_expressa.py', 'via_expressa_envio.py',
     'via_expressa_limpeza.py'))).hexdigest()[:16]


HTML = r"""<!doctype html>
<html lang="pt-BR">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>Biblio Preparador</title>
  <style>
    :root {
      color-scheme: light;
      --bg:#f5efe3; --card:#fffaf1; --card2:#eadcc8; --line:#decbb2;
      --green:#1f4d3a; --green2:#25845f; --gold:#bc7429;
      --text:#2b241f; --muted:#76695b; --red:#8a1f1f;
      font-family: system-ui, -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif;
    }
    * { box-sizing: border-box; }
    body { margin:0; background:var(--bg); color:var(--text); }
    .app { min-height:100vh; display:grid; grid-template-rows:auto 1fr; }
    header { background:var(--green); color:white; padding:16px 24px; display:flex; align-items:center; justify-content:space-between; gap:18px; }
    header h1 { margin:0; font-size:22px; }
    header small { opacity:.8; display:block; margin-top:2px; }
    .flow { display:grid; grid-template-columns:repeat(5, 1fr); border-bottom:1px solid var(--line); background:#fff7ea; }
    .tab { border:0; background:transparent; padding:12px 10px; color:var(--text); border-right:1px solid var(--line); cursor:pointer; }
    .tab strong { display:block; font-size:16px; }
    .tab span { color:var(--muted); font-size:12px; }
    .tab.active { background:var(--card2); box-shadow: inset 0 -4px 0 var(--green2); }
    main { padding:18px; max-width:1280px; width:100%; margin:0 auto; }
    .screen { display:none; }
    .screen.active { display:block; }
    .two { display:grid; grid-template-columns:minmax(320px,.85fr) minmax(460px,1.15fr); gap:16px; align-items:start; }
    .panel { background:var(--card); border:1px solid var(--line); border-radius:22px; padding:18px; box-shadow:0 10px 30px #0001; }
    h2 { margin:0 0 8px; font-size:28px; }
    h3 { margin:18px 0 10px; color:var(--green); }
    p { color:var(--muted); line-height:1.45; }
    .actions { display:flex; flex-wrap:wrap; gap:10px; margin-top:14px; }
    button, .fake-button { border:0; border-radius:999px; padding:11px 16px; font-weight:800; cursor:pointer; background:var(--green2); color:white; text-decoration:none; display:inline-flex; align-items:center; gap:8px; }
    button.secondary { background:#756a5f; }
    button.warn { background:var(--gold); }
    button.danger { background:var(--red); }
    button:disabled { opacity:.55; cursor:not-allowed; }
    input[type=file] { display:block; width:100%; border:1px dashed var(--line); border-radius:18px; padding:18px; background:#fffdf8; }
    .stats { display:grid; grid-template-columns:repeat(4,1fr); gap:10px; margin:16px 0; }
    .stat { background:#fffdf8; border:1px solid var(--line); border-radius:16px; padding:12px; }
    .stat b { display:block; color:var(--green); font-size:26px; }
    .stat span { color:var(--muted); font-size:12px; }
    .progress-card { background:#fffdf8; border:1px solid var(--line); border-radius:18px; padding:14px; }
    .bar { height:10px; background:#eadcc8; border-radius:99px; overflow:hidden; margin:10px 0; }
    .bar > div { height:100%; width:30%; background:linear-gradient(90deg,var(--green2),#70b38a); border-radius:99px; animation:pulse 2s ease-in-out infinite; }
    @keyframes pulse { 0%{width:20%} 50%{width:78%} 100%{width:35%} }
    .log { height:360px; overflow:auto; white-space:pre-wrap; font-family:ui-monospace, SFMono-Regular, Menlo, monospace; font-size:12px; line-height:1.35; background:#211c18; color:#f9ead6; border-radius:16px; padding:14px; }
    .muted { color:var(--muted); }
    .list { display:grid; gap:10px; }
    .row { display:grid; grid-template-columns:40px 1fr auto; gap:10px; align-items:center; background:#fffdf8; border:1px solid var(--line); border-radius:16px; padding:12px; }
    .icon { width:40px; height:40px; display:grid; place-items:center; border-radius:13px; background:#e1efe7; color:var(--green); font-weight:900; }
    .badge { padding:5px 9px; border-radius:999px; background:#eee4d8; color:var(--muted); font-size:12px; font-weight:800; }
    iframe.review { display:block; width:max(100%,1280px); height:min(82vh,870px); min-height:740px; border:0; background:#f5efe3; }
    .review-shell { overflow-x:auto; border:1px solid var(--line); border-radius:22px; background:#f5efe3; }
    .review-note { display:flex; justify-content:space-between; align-items:center; gap:12px; padding:12px 16px; background:#fff7ea; border-bottom:1px solid var(--line); }
    pre.status { white-space:pre-wrap; background:#fffdf8; border:1px solid var(--line); border-radius:16px; padding:14px; max-height:440px; overflow:auto; }
    .modal-backdrop { position:fixed; inset:0; background:#0008; display:none; align-items:center; justify-content:center; padding:22px; z-index:50; }
    .modal-backdrop.active { display:flex; }
    .modal { width:min(520px, 100%); background:var(--card); border:1px solid var(--line); border-radius:24px; padding:22px; box-shadow:0 30px 80px #0005; }
    .modal h2 { font-size:24px; }
    .modal p { margin:8px 0; }
    .modal .danger-text { color:var(--red); font-weight:800; }
    .modal-actions { display:flex; justify-content:flex-end; gap:10px; margin-top:18px; flex-wrap:wrap; }
    @media (max-width:900px) {
      .two { grid-template-columns:1fr; }
      .stats { grid-template-columns:repeat(2,1fr); }
      .flow { grid-template-columns:1fr; }
    }
  </style>
</head>
<body>
<div class="app">
  <header>
    <div><h1>Biblio Preparador</h1><small id="biblioteca">carregando biblioteca…</small></div>
    <button class="secondary" onclick="carregarStatus()">atualizar estado</button>
  </header>
  <nav class="flow">
    <button class="tab active" data-screen="entrada"><strong>1 Importar</strong><span>arquivos ou pasta</span></button>
    <button class="tab" data-screen="preparar"><strong>2 Preparar</strong><span>acompanhar lote</span></button>
    <button class="tab" data-screen="enviar"><strong>3 Enviar</strong><span>subir e limpar</span></button>
    <button class="tab" data-screen="revisar"><strong>4 Revisar</strong><span>bancada visual</span></button>
    <button class="tab" data-screen="concluir"><strong>5 Concluir</strong><span>resumo final</span></button>
  </nav>
  <main>
    <section class="screen active" id="entrada">
      <div class="two">
        <div class="panel">
          <h2>Importar materiais</h2>
          <p>Escolha arquivos, selecione uma pasta ou abra a pasta de entrada. O preparo real só começa quando você clicar em “Iniciar preparação”.</p>
          <form id="uploadForm">
            <input name="files" type="file" multiple webkitdirectory directory>
            <div class="actions">
              <button type="submit">importar selecionados</button>
              <button type="button" class="secondary" onclick="acao('abrir_entrada')">abrir pasta de entrada</button>
            </div>
          </form>
          <p class="muted" id="uploadMsg"></p>
          <hr>
          <h2>Consultar no Biblio</h2>
          <p>Verifique se os livros já existem sem preparar ou cadastrar. Lê OPF e texto das primeiras páginas, sem OCR. Arquivos selecionados são lidos em cópia temporária local, fora da entrada.</p>
          <input id="consultaArquivos" type="file" multiple accept=".pdf,.opf">
          <input id="consultaPasta" type="file" multiple webkitdirectory directory>
          <button class="secondary" onclick="consultarAcervo()">consultar selecionados</button>
          <a href="/api/consulta-relatorio" target="_blank">baixar último relatório CSV</a>
          <p id="consultaMsg" class="muted">Selecione arquivos ou uma pasta. Nenhum original será apagado ou movido.</p>
        </div>
        <div class="panel">
          <h2>Estado da biblioteca</h2>
          <div class="stats" id="stats"></div>
          <div class="actions">
            <button class="secondary" onclick="iniciarJob('reprocessar_pendentes')">reprocessar pendentes</button>
          </div>
          <pre class="status" id="statusTexto">carregando…</pre>
        </div>
      </div>
    </section>

    <section class="screen" id="preparar">
      <div class="two">
        <div class="panel">
          <h2>Preparar lote</h2>
          <details><summary>IA — leitura assistida dos pendentes</summary>
            <p>Páginas selecionadas (capa, rosto e créditos) serão enviadas ao Claude Opus 5.5 pelo Antigravity.
            Usa os limites da conta conectada; não envia o livro completo nem substitui sua revisão.</p>
            <p id="claudeEstado">consultando configuração…</p>
            <div class="actions"><button class="secondary" onclick="configurarClaude(true)">ativar Claude</button>
              <button class="secondary" onclick="configurarClaude(false)">desativar Claude</button>
              <button class="secondary" onclick="configurarGemini(true)">ativar Gemini de reserva</button>
              <button class="secondary" onclick="configurarGemini(false)">desativar Gemini de reserva</button></div>
            <p>Com a reserva ativada, o Gemini assume quando o Claude estiver indisponível.
              Respostas anteriores são reaproveitadas. Não repete OCR e não altera decisões manuais.</p>
          </details>
          <p>Este botão executa o equivalente ao ciclo completo do menu antigo, com OCR, preparo, conciliação, filas e resumo.</p>
          <div class="actions">
            <button onclick="iniciarJob('preparar')">iniciar preparação</button>
            <button class="secondary" onclick="iniciarJob('preparar_sem_internet')">preparar sem internet</button>
            <button class="secondary" onclick="iniciarJob('reprocessar_pendentes')">reprocessar pendentes com melhorias novas</button>
            <button class="secondary" onclick="mostrar('enviar')">ir para envio</button>
          </div>
        </div>
        <div class="panel">
          <h2>Centro de progresso</h2>
          <div class="progress-card">
            <b id="jobNome">Nenhum processo em execução</b>
            <div class="muted" id="jobEtapa">Aguardando ação do operador.</div>
            <div class="bar" id="jobBar" style="display:none"><div></div></div>
          </div>
          <h3>Atividade em tempo real</h3>
          <div class="log" id="jobLog">Quando iniciar uma tarefa, o andamento aparecerá aqui.</div>
        </div>
      </div>
    </section>

    <section class="screen" id="enviar">
      <div class="panel" style="margin-bottom:16px">
        <h2>Via Expressa do Drive</h2>
        <div class="actions">
          <label for="expressaBase">Pasta dos lotes</label>
          <input id="expressaBase" type="text" style="flex:1;min-width:16em" placeholder="remoto:caminho ou pasta local">
          <button class="secondary" onclick="listarExpressa()">listar lotes</button>
        </div>
        <div class="actions" style="margin-top:10px">
          <label for="expressaLote">Lote</label>
          <select id="expressaLote" onchange="estadoExpressa(this.value)" style="flex:1"></select>
          <button id="expressaValidar" onclick="iniciarExpressa('validar')" disabled>validar lote</button>
          <button id="expressaEnviar" class="warn" onclick="confirmarExpressa()" disabled>enviar aptos</button>
          <a id="expressaRelatorio" hidden>relatório</a>
          <a id="expressaEnvio" hidden>resultados de envio</a>
          <a id="expressaRelatorioIA" hidden>evidências da IA</a>
        </div>
        <p id="expressaResumo" role="status" class="muted">Selecione um lote preparado para validar.</p>
        <p id="expressaSemManifesto" class="muted" hidden></p>
        <div class="actions">
          <button id="expressaRever" class="secondary" onclick="confirmarRevisaoExpressa()" hidden>reavaliar correspondências</button>
          <button id="expressaIALote" class="secondary" onclick="confirmarIALote()" hidden>analisar pendências com IA</button>
        </div>
        <details id="expressaPendencias" hidden>
          <summary>Pendências por livro</summary>
          <div id="expressaPendenciasLista"></div>
        </details>
        <details>
          <summary>Chave da API neste Mac</summary>
          <div class="actions">
            <label for="expressaChave">Chave</label>
            <input id="expressaChave" type="password" autocomplete="off">
            <button class="secondary" onclick="guardarChaveExpressa()">guardar no Chaves do macOS</button>
          </div>
          <p id="expressaChaveEstado" role="status" class="muted"></p>
        </details>
      </div>
      <div class="two">
        <div class="panel">
          <h2>Enviar para o Biblio</h2>
          <p>Primeiro simule ou veja a fila. O envio real pede confirmação.</p>
          <div class="list">
            <div class="row"><div class="icon">✓</div><div><b>Simular envio unificado</b><br><span class="muted">Mostra a fila realmente selecionável para envio, sem cadastrar.</span></div><button onclick="iniciarJob('simular_envio')">simular</button></div>
            <div class="row"><div class="icon">↑</div><div><b>Enviar fila pronta</b><br><span class="muted">Envia somente o que está pendente na fila: livros, documentos, acadêmicos e revistas.</span></div><button class="warn" onclick="confirmarEnviar()">enviar agora</button></div>
          </div>
          <h3>Limpar PDFs com backup conferido</h3>
          <label for="catalogoBackup">Pasta de backup do Catálogo</label>
          <input id="catalogoBackup" type="text" style="width:100%" placeholder="remoto:caminho/Catalogo ou pasta local">
          <div class="actions">
            <button class="secondary" onclick="iniciarLimpezaBackup('limpeza_previa')">simular limpeza</button>
            <button id="limpezaBackupExecutar" class="danger" onclick="confirmarLimpeza()" disabled>mover para a Lixeira</button>
            <a href="/api/via-expressa?relatorio=limpeza" id="limpezaBackupRelatorio" hidden>prévia detalhada</a>
          </div>
          <p id="limpezaBackupResumo" class="muted" role="status"></p>
        </div>
        <div class="panel">
          <h2>Progresso do envio</h2>
          <div class="progress-card">
            <b id="jobNomeEnvio">Aguardando</b>
            <div class="muted" id="jobEtapaEnvio">Use uma das ações ao lado.</div>
            <div class="bar" id="jobBarEnvio" style="display:none"><div></div></div>
          </div>
          <h3>Atividade</h3>
          <div class="log" id="jobLogEnvio">Sem atividade ainda.</div>
        </div>
      </div>
    </section>

    <section class="screen" id="revisar">
      <div class="review-shell">
        <div class="review-note">
          <div><b>4 Revisar pendentes</b><br><span class="muted">Abre a bancada visual aprovada em uma aba/janela local.</span></div>
          <div class="actions">
            <button onclick="iniciarJob('abrir_revisao')">abrir bancada</button>
            <button class="secondary" onclick="iniciarJob('reprocessar_pendentes')">reprocessar todos em revisão</button>
            <button class="secondary" onclick="mostrar('enviar')">← Enviar</button>
            <button onclick="mostrar('concluir')">Concluir</button>
          </div>
        </div>
        <div class="panel" style="margin:18px">
          <h2>Bancada aprovada</h2>
          <p>A revisão real continua usando a bancada já testada: lista à esquerda, PDF no centro e metadados à direita.</p>
          <div class="log" id="jobLogRevisao">Clique em “abrir bancada”.</div>
        </div>
      </div>
    </section>

    <section class="screen" id="concluir">
      <div class="two">
        <div class="panel">
          <h2>Conclusão do lote</h2>
          <p>Use esta tela para conferir o estado final antes de encerrar.</p>
          <div class="actions">
            <button onclick="carregarStatus()">atualizar resumo</button>
            <button class="secondary" onclick="mostrar('entrada')">novo lote</button>
          </div>
        </div>
        <div class="panel">
          <h2>Resumo</h2>
          <div class="stats" id="statsFinal"></div>
          <pre class="status" id="statusFinal">carregando…</pre>
        </div>
      </div>
    </section>
  </main>
  <div class="modal-backdrop" id="confirmModal" role="dialog" aria-modal="true" aria-labelledby="modalTitulo">
    <div class="modal">
      <h2 id="modalTitulo">Confirmar ação</h2>
      <p id="modalTexto"></p>
      <p class="danger-text" id="modalAlerta"></p>
      <div class="modal-actions">
        <button class="secondary" onclick="fecharModal()">Cancelar</button>
        <button id="modalConfirmar" class="warn">Confirmar</button>
      </div>
    </div>
  </div>
</div>

<script>
let jobAtual = null;
let telaAtual = 'entrada';
const telasJob = {preparar:['jobNome','jobEtapa','jobLog','jobBar'], enviar:['jobNomeEnvio','jobEtapaEnvio','jobLogEnvio','jobBarEnvio'], revisar:['jobNome','jobEtapa','jobLogRevisao','jobBar']};

document.querySelectorAll('.tab').forEach(btn => btn.addEventListener('click', () => mostrar(btn.dataset.screen)));
function $(id){ return document.getElementById(id); }
function mostrar(id){
  telaAtual = id;
  document.querySelectorAll('.screen').forEach(s => s.classList.toggle('active', s.id === id));
  document.querySelectorAll('.tab').forEach(t => t.classList.toggle('active', t.dataset.screen === id));
  if(location.hash !== '#' + id) history.replaceState(null, '', '#' + id);
  if(id === 'concluir') carregarStatus();
  if(id === 'enviar' && !$('expressaBase').value) configurarExpressa();
  if(id === 'revisar') carregarStatus();
}
async function api(path, body){
  const opt = body ? {method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify(body)} : {};
  const r = await fetch(path, opt);
  if(!r.ok) {
    const erro = await r.text();
    let motivo;
    try { motivo = JSON.parse(erro).erro; } catch(e) {}
    throw new Error(motivo || erro);
  }
  return await r.json();
}
function renderStats(data, alvo){
  const nomes = {entrada:'Entrada', revisao:'Revisão', prontos:'Prontos', documentos:'Docs', academicos:'Acadêmicos', revistas:'Revistas', descarte:'Descarte'};
  alvo.innerHTML = Object.entries(nomes).map(([k,n]) => `<div class="stat"><b>${data[k] ?? 0}</b><span>${n}</span></div>`).join('');
}
async function carregarStatus(){
  const data = await api('/api/status');
  $('biblioteca').textContent = data.raiz;
  renderStats(data.contagens, $('stats'));
  renderStats(data.contagens, $('statsFinal'));
  $('statusTexto').textContent = data.status;
  $('statusFinal').textContent = data.status;
  const ia = await api('/api/claude');
  $('claudeEstado').textContent = `${ia.ativo ? 'Ativo' : 'Desativado'} — ${ia.modelo}. ` +
    `Gemini de reserva: ${ia.gemini_reserva ? 'ativado' : 'desativado'}. ` +
    (ia.cli_disponivel ? 'Antigravity CLI localizado.' : 'Instale o CLI oficial agy e conecte sua conta.');
}
async function configurarClaude(ativo){
  try {
    await api('/api/claude', {ativo});
    await carregarStatus();
  } catch(e) { alert('Não foi possível configurar o Claude: ' + e.message); }
}
async function configurarGemini(ativo){
  try {
    await api('/api/claude', {gemini_reserva:ativo});
    await carregarStatus();
  } catch(e) { alert('Não foi possível configurar a reserva: ' + e.message); }
}
async function acao(nome){
  const data = await api('/api/action', {action:nome});
  if(data.message) alert(data.message);
  await carregarStatus();
}
async function consultarAcervo(){
  const arquivos = [...$('consultaArquivos').files, ...$('consultaPasta').files].filter(f => /\.(pdf|opf)$/i.test(f.name));
  if (!arquivos.length) { $('consultaMsg').textContent = 'Selecione PDF ou OPF para consultar.'; return; }
  const form = new FormData();
  arquivos.forEach(f => form.append('files', f, f.webkitRelativePath || f.name));
  $('consultaMsg').textContent = 'Lendo seleção local…';
  try {
    const resp = await fetch('/api/consultar-acervo', {method:'POST', body:form});
    const out = await resp.json();
    if (!resp.ok) throw new Error(out.erro || 'Falha na consulta');
    jobAtual = out.job_id;
    $('consultaMsg').textContent = 'Consulta iniciada. Acompanhe no centro de progresso; o relatório fica disponível neste painel.';
    mostrar('preparar'); atualizarJob();
  } catch(e) { $('consultaMsg').textContent = e.message; }
}
async function iniciarJob(action){
  if(action.includes('envio') || action.includes('limpeza')) mostrar('enviar');
  if(action.includes('preparar') || action.includes('reprocessar')) mostrar('preparar');
  if(action.includes('abrir_revisao')) mostrar('revisar');
  const data = await api('/api/action', {action});
  jobAtual = data.job_id;
  atualizarJob();
}
function abrirModal({titulo, texto, alerta, classe='warn', confirmarTexto='Confirmar', acao}) {
  $('modalTitulo').textContent = titulo;
  $('modalTexto').textContent = texto;
  $('modalAlerta').textContent = alerta || '';
  const botao = $('modalConfirmar');
  botao.textContent = confirmarTexto;
  botao.className = classe;
  botao.onclick = () => { fecharModal(); acao(); };
  $('confirmModal').classList.add('active');
}
function fecharModal(){ $('confirmModal').classList.remove('active'); }
function confirmarEnviar(){
  abrirModal({
    titulo: 'Enviar materiais para o Biblio?',
    texto: 'A fila pronta será cadastrada no servidor do Biblio como material público.',
    alerta: 'Antes do envio, o motor consulta duplicidade e evita reenviar o que já existir, mas esta é uma ação real.',
    confirmarTexto: 'Sim, enviar agora',
    classe: 'warn',
    acao: () => iniciarJob('enviar_tudo')
  });
}
let loteExpressa = '';
let resumoExpressa = {};
async function configurarExpressa(){
  try {
    const dados = await api('/api/via-expressa');
    renderizarLimpezaBackup(dados.limpeza || {}, dados.catalogo);
    if (!$('expressaBase').value) $('expressaBase').value = dados.base || '';
    if (dados.job_id && !jobAtual) {
      jobAtual = dados.job_id;
      atualizarJob();
    }
    if (dados.ultima && !loteExpressa) loteExpressa = dados.ultima;
    if (dados.base && !$('expressaLote').options.length) await listarExpressa();
  } catch(e) { $('expressaResumo').textContent = e.message; }
}
async function listarExpressa(){
  $('expressaResumo').textContent = 'Listando lotes…';
  try {
    const dados = await api('/api/via-expressa', {acao:'listar', base:$('expressaBase').value});
    const select = $('expressaLote');
    select.replaceChildren(new Option('Selecione um lote', ''));
    for(const origem of dados.lotes) select.add(new Option(origem.split('/').pop(), origem));
    const semManifesto = dados.sem_manifesto || [];
    $('expressaSemManifesto').hidden = !semManifesto.length;
    $('expressaSemManifesto').textContent = semManifesto.length ?
      'Pastas aguardando manifesto: ' + semManifesto.map(p=>p.split('/').pop()).join(', ') : '';
    select.value = dados.lotes.includes(loteExpressa) ? loteExpressa : '';
    await estadoExpressa(select.value);
    if (!dados.lotes.length) $('expressaResumo').textContent = 'Nenhum lote encontrado nessa pasta.';
  } catch(e) { $('expressaResumo').textContent = e.message; }
}
async function estadoExpressa(origem){
  loteExpressa = origem;
  resumoExpressa = {};
  $('expressaValidar').disabled = !origem;
  $('expressaEnviar').disabled = true;
  $('expressaRelatorio').hidden = true;
  $('expressaEnvio').hidden = true;
  $('expressaRelatorioIA').hidden = true;
  $('expressaRever').hidden = true;
  $('expressaIALote').hidden = true;
  $('expressaPendencias').hidden = true;
  if (!origem) {
    $('expressaResumo').textContent = 'Selecione um lote preparado para validar.';
    return;
  }
  try {
    const consulta = '?origem=' + encodeURIComponent(origem);
    const dados = await api('/api/via-expressa' + consulta);
    if (origem !== loteExpressa) return;
    resumoExpressa = dados.estado || {};
    const d = resumoExpressa;
    if (!d.relatorio) {
      $('expressaResumo').textContent = 'Este lote ainda precisa ser validado.';
      return;
    }
    const t = d.andamento || {};
    const totalEnvio = Object.values(d.enviados || {}).reduce((a,b)=>a+b,0);
    $('expressaResumo').textContent =
      `Revisão ${d.revisao || 'sem data'}. ${t.cadastrado || 0} confirmados, ${d.pendentes} livros e ${d.materiais_pendentes || 0} outros materiais por enviar, ` +
      `${d.correspondencias} correspondências, ${t.revisar || 0} em revisão e ${t.outro_tipo || 0} de outros tipos. ` +
      (d.motivo_bloqueio || (d.ultimo_erro ? `Última interrupção em ${d.ultimo_erro.tombo}: ${d.ultimo_erro.motivo}` : ''));
    if (d.aprovados_ia) $('expressaResumo').textContent += ` ${d.aprovados_ia} aprovações por evidência verificável.`;
    $('expressaRelatorioIA').href = '/api/via-expressa' + consulta + '&relatorio=ia';
    $('expressaRelatorioIA').hidden = !d.relatorio_ia;
    $('expressaRever').hidden = !d.correspondencias;
    $('expressaRever').disabled = !!d.motivo_bloqueio;
    $('expressaIALote').hidden = !d.pendencias.some(i => i.estado === 'revisar' && !i.ia);
    $('expressaIALote').disabled = false;
    renderizarPendenciasExpressa(d.pendencias || [], origem, d.sha);
    $('expressaRelatorio').href = '/api/via-expressa' + consulta + '&relatorio=validacao';
    $('expressaRelatorio').hidden = false;
    $('expressaEnvio').href = '/api/via-expressa' + consulta + '&relatorio=envio';
    $('expressaEnvio').hidden = !totalEnvio && !d.ultimo_erro;
    $('expressaEnviar').textContent = totalEnvio || d.ultimo_erro ? 'retomar envio' : 'enviar aptos';
    $('expressaEnviar').disabled = !(d.pendentes || d.materiais_pendentes) || !!d.motivo_bloqueio;
  } catch(e) { $('expressaResumo').textContent = e.message; }
}
function renderizarPendenciasExpressa(itens, origem, sha){
  const lista = $('expressaPendenciasLista');
  lista.replaceChildren();
  $('expressaPendencias').hidden = !itens.length;
  const nomes = {correspondencia:'Conferir catálogo', revisar:'Revisão', outro_tipo:'Outro tipo'};
  for(const i of itens){
    const linha = document.createElement('div');
    linha.className = 'progress-card';
    const titulo = document.createElement('b');
    titulo.textContent = `${i.tombo || ''} · ${i.titulo || 'Sem título'}`;
    const texto = document.createElement('p');
    texto.textContent = [nomes[i.estado], i.motivo, i.destino, i.proximo_passo].filter(Boolean).join(' · ');
    linha.append(titulo, texto);
    if(i.estado === 'correspondencia'){
      if (i.id && Number.isSafeInteger(Number(i.id))){
        const a = document.createElement('a');
        a.href = 'https://biblio.pibcuritiba.org.br/livros/' + Number(i.id);
        a.target = '_blank';
        a.textContent = 'Conferir ficha ' + i.id;
        linha.append(a, document.createTextNode(' '));
      }
      const id = document.createElement('input');
      id.setAttribute('aria-label','ID conferido no catálogo');
      id.placeholder = 'ID conferido';
      id.inputMode = 'numeric';
      if(i.id) id.value = i.id;
      const motivo = document.createElement('input');
      motivo.setAttribute('aria-label','Evidência de que é a mesma edição');
      motivo.placeholder = 'Evidência da mesma edição';
      const botao = document.createElement('button');
      botao.className = 'secondary';
      botao.textContent = 'vincular ao catálogo';
      botao.onclick = () => {
        if(!id.value.trim() || !motivo.value.trim()) {
          $('expressaResumo').textContent = 'Informe o ID e a evidência de que é a mesma edição.';
          return;
        }
        iniciarExpressa('vincular', origem, sha, {tombo:i.tombo, id_remoto:id.value.trim(), motivo:motivo.value.trim()});
      };
      linha.append(id, motivo, botao);
    } else if(i.estado === 'revisar' && i.tombo){
      const botao = document.createElement('button');
      botao.className = 'secondary';
      botao.textContent = 'analisar com IA';
      botao.onclick = () => abrirModal({
        titulo:'Analisar páginas selecionadas?',
        texto:'A IA configurada no Biblio vai consultar uma amostra do PDF e registrar hipóteses e evidências.',
        confirmarTexto:'Analisar com IA',
        acao:()=>iniciarExpressa('ia', origem, sha, {tombo:i.tombo})
      });
      linha.append(botao);
      if (i.ia){
        const prova = document.createElement('details');
        const resumo = document.createElement('summary');
        resumo.textContent = 'Resultado da análise';
        const resultado = document.createElement('pre');
        resultado.style.whiteSpace = 'pre-wrap';
        resultado.textContent = JSON.stringify(i.ia, null, 2);
        prova.append(resumo, resultado);
        linha.append(prova);
      }
    }
    lista.append(linha);
  }
}
function confirmarIALote(){
  const {sha} = resumoExpressa;
  const origem = loteExpressa;
  abrirModal({
    titulo:'Analisar todas as pendências bibliográficas?',
    texto:'O provedor de IA configurado vai receber apenas páginas selecionadas de cada PDF. O resultado com evidências fica no painel.',
    confirmarTexto:'Analisar pendências',
    acao:()=>iniciarExpressa('ia_lote', origem, sha)
  });
}
function confirmarRevisaoExpressa(){
  const {sha, correspondencias} = resumoExpressa;
  const origem = loteExpressa;
  abrirModal({
    titulo:'Reavaliar correspondências no catálogo?',
    texto:`Conferir ${correspondencias} correspondências. O motor cadastra os livros que o remetente oficial distinguir dos registros existentes.`,
    confirmarTexto:'Reavaliar e enviar os distintos',
    acao:()=>iniciarExpressa('rever', origem, sha)
  });
}
async function guardarChaveExpressa(){
  const input = $('expressaChave');
  if (!input.value.trim()) return;
  try {
    await api('/api/via-expressa', {acao:'guardar_chave', chave:input.value.trim()});
    input.value = '';
    $('expressaChaveEstado').textContent = 'Chave guardada no Chaves do macOS.';
  } catch(e) { $('expressaChaveEstado').textContent = e.message; }
}
function confirmarExpressa(){
  const {lote, revisao, pendentes, materiais_pendentes, sha} = resumoExpressa;
  const origem = loteExpressa;
  abrirModal({
    titulo: 'Cadastrar materiais no Biblio?',
    texto: `${lote} · revisão ${revisao || 'sem data'} · até ${pendentes} livros e ${materiais_pendentes || 0} outros materiais aptos.`,
    alerta:'O motor consulta o catálogo e registra o resultado de cada livro.',
    confirmarTexto:'Sim, iniciar envio',
    acao:()=>iniciarExpressa('enviar', origem, sha)
  });
}
async function iniciarExpressa(acao, origem=loteExpressa, sha, opcoes={}){
  try {
    const dados = await api('/api/via-expressa', {acao, origem, sha, ...opcoes});
    jobAtual = dados.job_id;
    $('expressaValidar').disabled = true;
    $('expressaEnviar').disabled = true;
    $('expressaRever').disabled = true;
    $('expressaIALote').disabled = true;
    atualizarJob();
  } catch(e) { $('expressaResumo').textContent = e.message; }
}
let previaLimpeza = {};
function renderizarLimpezaBackup(dados, catalogo){
  previaLimpeza = dados;
  if (!$('catalogoBackup').value) $('catalogoBackup').value = dados.catalogo || catalogo || '';
  const podeExecutar = dados.sha && dados.aptos > dados.movidos &&
      $('catalogoBackup').value === dados.catalogo;
  $('limpezaBackupExecutar').disabled = !podeExecutar;
  $('limpezaBackupRelatorio').hidden = !dados.sha;
  $('limpezaBackupResumo').textContent = dados.sha ?
      `${dados.aptos} PDFs com backup conferido, ${dados.pendentes} mantidos e ${dados.movidos} movidos. ` +
      `${(dados.bytes / 1000000).toFixed(1)} MB na prévia.` : 'Gere uma prévia antes de mover cópias locais.';
}
$('catalogoBackup').addEventListener('input', ()=>{
  $('limpezaBackupExecutar').disabled = !previaLimpeza.sha ||
    previaLimpeza.aptos <= previaLimpeza.movidos ||
    $('catalogoBackup').value !== previaLimpeza.catalogo;
});
async function iniciarLimpezaBackup(acao, sha){
  try {
    const dados = await api('/api/via-expressa', {acao, catalogo:$('catalogoBackup').value, sha});
    jobAtual = dados.job_id;
    $('limpezaBackupExecutar').disabled = true;
    atualizarJob();
  } catch(e) { $('limpezaBackupResumo').textContent = e.message; }
}
function confirmarLimpeza(){
  const {sha, aptos, movidos} = previaLimpeza;
  abrirModal({
    titulo:'Liberar PDFs locais?',
    texto:`Mover até ${aptos - movidos} PDFs para a Lixeira do Mac.`,
    alerta:'O motor volta a conferir o cadastro e a cópia no backup antes de mover cada PDF.',
    confirmarTexto:'Mover PDFs para a Lixeira',
    classe:'danger',
    acao:()=>iniciarLimpezaBackup('limpeza_executar', sha)
  });
}
async function atualizarJob(){
  if(!jobAtual) return;
  const data = await api('/api/job?id=' + encodeURIComponent(jobAtual));
  const map = telaAtual === 'enviar' ? telasJob.enviar : telaAtual === 'revisar' ? telasJob.revisar : telasJob.preparar;
  $(map[0]).textContent = data.nome + ' — ' + data.estado;
  $(map[1]).textContent = data.etapa_atual || 'aguardando…';
  $(map[2]).textContent = (data.linhas || []).join('\n');
  $(map[2]).scrollTop = $(map[2]).scrollHeight;
  $(map[3]).style.display = data.estado === 'rodando' ? 'block' : 'none';
  if(data.estado === 'concluido' || data.estado === 'erro') {
    carregarStatus();
    if(data.nome.startsWith('Via Expressa')) {
      estadoExpressa(loteExpressa);
      const espaco = await api('/api/via-expressa');
      renderizarLimpezaBackup(espaco.limpeza || {}, espaco.catalogo);
    }
  }
  if(data.estado === 'rodando') setTimeout(atualizarJob, 1200);
}
$('uploadForm').addEventListener('submit', async ev => {
  ev.preventDefault();
  const form = new FormData(ev.target);
  $('uploadMsg').textContent = 'importando…';
  const r = await fetch('/api/upload', {method:'POST', body:form});
  const data = await r.json();
  $('uploadMsg').textContent = data.message;
  await carregarStatus();
});
const telaInicial = (location.hash || '#entrada').slice(1);
mostrar(['entrada','preparar','enviar','revisar','concluir'].includes(telaInicial) ? telaInicial : 'entrada');
carregarStatus();
</script>
</body>
</html>
"""


class Handler(BaseHTTPRequestHandler):
    raiz: pathlib.Path = svc.biblioteca_padrao()

    def log_message(self, fmt, *args):  # noqa: D401
        sys.stderr.write("BiblioApp: " + (fmt % args) + "\n")

    def _json(self, dados, status=200):
        bruto = json.dumps(dados, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(bruto)))
        self.end_headers()
        self.wfile.write(bruto)

    def _html(self):
        bruto = HTML.encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(bruto)))
        self.end_headers()
        self.wfile.write(bruto)

    def do_GET(self):
        url = urllib.parse.urlparse(self.path)
        if url.path == "/":
            self._html()
            return
        if url.path == "/api/health":
            self._json({
                "ok": True,
                "app": APP_ID,
                "raiz": str(self.raiz),
                "versao_motor": VERSAO_MOTOR,
                "caminho_motor": str(_BASE_MOTOR),
                "ocupado": bool(svc.JOBS.ultimo() and svc.JOBS.ultimo().estado == 'rodando'),
            })
            return
        if url.path == "/api/claude":
            self._json(consultar_claude.status())
            return
        if url.path == "/api/via-expressa":
            self._via_expressa_get(url)
            return
        if url.path == "/api/consulta-relatorio":
            pasta = self.raiz / '_controle' / 'consultas-acervo'
            arquivos = sorted(pasta.glob('consulta-*.csv'))
            if not arquivos:
                self.send_error(404, 'Nenhum relatório de consulta disponível')
                return
            bruto = arquivos[-1].read_bytes()
            self.send_response(200)
            self.send_header('Content-Type', 'text/csv; charset=utf-8')
            self.send_header('Content-Disposition', 'attachment; filename="consulta-biblio.csv"')
            self.send_header('Content-Length', str(len(bruto)))
            self.end_headers(); self.wfile.write(bruto)
            return
        if url.path == "/api/status":
            try:
                self._json({
                    "raiz": str(self.raiz),
                    "contagens": svc.contagens_basicas(self.raiz),
                    "status": svc.status_texto(self.raiz),
                })
            except Exception as exc:
                self._json({"erro": str(exc)}, 500)
            return
        if url.path == "/api/job":
            job_id = urllib.parse.parse_qs(url.query).get("id", [""])[0]
            job = svc.JOBS.obter(job_id)
            if not job:
                self._json({"erro": "processo não encontrado"}, 404)
            else:
                self._json(job.como_dict())
            return
        self.send_error(404)

    def do_POST(self):
        url = urllib.parse.urlparse(self.path)
        if url.path == "/api/claude":
            # Configuração com transmissão à nuvem: não aceitar formulário cross-site.
            origin = self.headers.get('Origin')
            host = self.headers.get('Host', '')
            if (urllib.parse.urlparse('http://' + host).hostname not in ('127.0.0.1', 'localhost')
                    or (origin and origin != 'http://' + host)) or \
                    self.headers.get('Content-Type', '').split(';')[0] != 'application/json':
                self._json({'erro': 'requisição deve partir do próprio aplicativo'}, 403)
                return
            job = svc.JOBS.ultimo()
            if job and job.estado == 'rodando':
                self._json({'erro': 'aguarde o processamento terminar para mudar a configuração'}, 409)
                return
            try:
                tamanho = int(self.headers.get('Content-Length', '0'))
                if not 0 < tamanho <= 1024:
                    raise ValueError('requisição inválida')
                dados = json.loads(self.rfile.read(tamanho))
                if not isinstance(dados, dict) or set(dados) not in ({'ativo'}, {'gemini_reserva'}):
                    raise ValueError('informe apenas a configuração que deseja alterar')
                self._json(consultar_claude.configurar_reserva(dados['gemini_reserva'])
                           if 'gemini_reserva' in dados else consultar_claude.configurar(dados.get('ativo')))
            except (ValueError, OSError, RuntimeError, AttributeError) as exc:
                self._json({'erro': str(exc)}, 400)
            return
        if url.path == "/api/via-expressa":
            self._via_expressa_post()
            return
        if url.path == "/api/action":
            tamanho = int(self.headers.get("Content-Length", "0"))
            dados = json.loads(self.rfile.read(tamanho) or b"{}")
            self._action(dados.get("action", ""))
            return
        if url.path == "/api/upload":
            self._upload()
            return
        if url.path == "/api/consultar-acervo":
            self._consultar_acervo()
            return
        self.send_error(404)

    def _via_expressa_get(self, url):
        try:
            filtros = urllib.parse.parse_qs(url.query)
            origem = filtros.get("origem", [""])[0]
            config = expressa.ler(expressa.pasta_controle(self.raiz) / "origem.json", {})
            estado = expressa.estado(self.raiz, origem)
            relatorio = filtros.get("relatorio", [""])[0]
            if relatorio:
                if relatorio == "limpeza":
                    arquivo = limpeza.plano_path(self.raiz)
                elif estado and relatorio == "validacao":
                    arquivo = expressa.controle_lote(self.raiz, origem) / "validacao.json"
                elif estado and relatorio == "envio":
                    arquivo = expressa.arquivo_envio(self.raiz, origem, estado["sha"])
                elif estado and relatorio == "ia":
                    arquivo = expressa.controle_lote(self.raiz, origem) / ("ia-" + estado["sha"] + ".json")
                else:
                    self.send_error(404, "Relatório não encontrado")
                    return
                if not arquivo.is_file():
                    self.send_error(404, "Relatório não encontrado")
                    return
                bruto = arquivo.read_bytes()
                self.send_response(200)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Content-Disposition", f'attachment; filename="via-expressa-{relatorio}.json"')
                self.send_header("Content-Length", str(len(bruto)))
                self.end_headers()
                self.wfile.write(bruto)
                return
            job = svc.JOBS.ultimo()
            self._json({"base": config.get("base", ""), "ultima": config.get("ultima", ""),
                        "estado": estado, "limpeza": limpeza.status(self.raiz),
                        "catalogo": config.get("catalogo", ""),
                        "job_id": job.id if job and job.estado == "rodando"
                        and job.nome.startswith("Via Expressa") else None})
        except (ValueError, OSError, KeyError) as exc:
            self._json({"erro": str(exc)}, 400)

    def _via_expressa_post(self):
        host = self.headers.get("Host", "")
        origin = self.headers.get("Origin")
        if (not re.fullmatch(r"(127\.0\.0\.1|localhost)(?::[0-9]+)?", host)
                or (origin and origin != "http://" + host)
                or self.headers.get("Content-Type", "").split(";")[0] != "application/json"):
            self._json({"erro": "Requisição deve partir do próprio aplicativo."}, 403)
            return
        try:
            tamanho = int(self.headers.get("Content-Length", "0"))
            if not 0 < tamanho <= 8192:
                raise ValueError("Requisição inválida")
            dados = expressa.via.objeto(json.loads(self.rfile.read(tamanho)), "requisição")
            acao = dados.get("acao")
            if acao == "guardar_chave":
                chave = expressa.via.texto(dados.get("chave"))
                if not chave or len(chave) > 1024 or not chave.isprintable():
                    raise ValueError("Informe uma chave válida.")
                job = svc.JOBS.ultimo()
                if job and job.estado == "rodando":
                    raise RuntimeError("Aguarde a tarefa ativa terminar para trocar a chave.")
                programa = ("import sys, via_expressa as v; "
                            "v.carregar_motor('api_chaves','enviar-livro-api.py')"
                            ".guardar_chave_chaves(sys.stdin.read())")
                proc = subprocess.run([sys.executable, "-c", programa], input=chave,
                                      cwd=_BASE_MOTOR, text=True, capture_output=True,
                                      env=svc.ambiente_app(), timeout=35)
                if proc.returncode != 0:
                    raise ValueError("Não foi possível guardar a chave no Chaves do macOS.")
                self._json({"ok": True})
                return
            if acao == "listar":
                base = expressa.normalizar_origem(dados.get("base"))
                pastas = expressa.inventario_lotes(base)
                caminho = expressa.pasta_controle(self.raiz) / "origem.json"
                config = expressa.ler(caminho, {})
                expressa.salvar(caminho, {**config, "base": base})
                self._json({"lotes": [i["origem"] for i in pastas if i["pronto"]],
                            "sem_manifesto": [i["origem"] for i in pastas if not i["pronto"]]})
                return
            if acao in ("limpeza_previa", "limpeza_executar"):
                catalogo = expressa.normalizar_origem(dados.get("catalogo"))
                comando = svc.python_cmd(
                    "via_expressa_limpeza.py", "simular" if acao == "limpeza_previa" else "executar",
                    "--raiz", str(self.raiz), "--catalogo", catalogo)
                if acao == "limpeza_executar":
                    sha = expressa.via.digest(dados.get("sha"))
                    previa = limpeza.status(self.raiz)
                    if (previa.get("sha") != sha or previa.get("catalogo") != catalogo
                            or previa["aptos"] <= previa["movidos"]):
                        raise ValueError("Gere uma prévia com PDFs conferidos antes de continuar.")
                    comando.extend(["--sha", sha])
                titulo = "Via Expressa · Limpeza com backup"
                job = svc.JOBS.iniciar(titulo, [svc.Etapa(titulo, comando)], exclusivo=True)
                caminho = expressa.pasta_controle(self.raiz) / "origem.json"
                expressa.salvar(caminho, {**expressa.ler(caminho, {}), "catalogo": catalogo})
                self._json({"job_id": job.id})
                return
            if acao not in ("validar", "enviar", "rever", "vincular", "ia", "ia_lote"):
                raise ValueError("Ação da Via Expressa desconhecida")
            origem = expressa.normalizar_origem(dados.get("origem"))
            comando = svc.python_cmd("via_expressa_envio.py", acao, "--raiz", str(self.raiz),
                                     "--origem", origem)
            titulos = {"validar": "Validação", "enviar": "Envio",
                       "rever": "Reavaliação de correspondências", "vincular": "Vínculo com catálogo",
                       "ia": "Análise bibliográfica com IA", "ia_lote": "Análise do lote com IA"}
            titulo = "Via Expressa · " + titulos[acao]
            if acao != "validar":
                sha = expressa.via.digest(dados.get("sha"))
                estado = expressa.estado(self.raiz, origem)
                if estado.get("sha") != sha:
                    raise ValueError("Valide a revisão atual antes de continuar.")
                if acao in ("enviar", "rever"):
                    quantidade = (estado["pendentes"] + estado["materiais_pendentes"]
                                  if acao == "enviar" else estado["correspondencias"])
                    if estado.get("motivo_bloqueio") or not quantidade:
                        raise ValueError("A revisão não tem itens pendentes para esta ação.")
                comando.extend(["--sha", sha])
            if acao in ("vincular", "ia"):
                tombo = expressa.via.texto(dados.get("tombo"))
                if not tombo:
                    raise ValueError("Selecione um tombo.")
                comando.append("--tombo=" + tombo)
            if acao == "vincular":
                id_remoto = expressa.via.texto(dados.get("id_remoto"))
                motivo = expressa.via.texto(dados.get("motivo"))
                if not re.fullmatch(r"[1-9][0-9]*", id_remoto) or not motivo:
                    raise ValueError("Informe o ID e a evidência da edição.")
                comando.extend(["--id-remoto=" + id_remoto, "--motivo=" + motivo])
            job = svc.JOBS.iniciar(titulo, [svc.Etapa(titulo, comando)], exclusivo=True)
            caminho = expressa.pasta_controle(self.raiz) / "origem.json"
            expressa.salvar(caminho, {**expressa.ler(caminho, {}), "ultima": origem})
            self._json({"job_id": job.id})
        except subprocess.TimeoutExpired:
            self._json({"erro": "O Chaves do macOS não respondeu a tempo."}, 400)
        except (ValueError, OSError, RuntimeError, KeyError) as exc:
            self._json({"erro": str(exc)}, 400)

    def _action(self, action: str):
        try:
            if action == "abrir_entrada":
                svc.abrir_entrada(self.raiz)
                self._json({"ok": True, "message": "Pasta de entrada aberta."})
            elif action == "preparar":
                job = svc.JOBS.iniciar("Preparação completa", svc.etapas_preparar(self.raiz, True))
                self._json({"ok": True, "job_id": job.id})
            elif action == "preparar_sem_internet":
                job = svc.JOBS.iniciar("Preparação sem internet", svc.etapas_preparar(self.raiz, False))
                self._json({"ok": True, "job_id": job.id})
            elif action == "reprocessar_pendentes":
                job = svc.JOBS.iniciar("Reprocessamento dos pendentes", svc.etapas_reprocessar_pendentes(self.raiz))
                self._json({"ok": True, "job_id": job.id})
            elif action == "simular_envio":
                job = svc.JOBS.iniciar("Simulação de envio", svc.etapas_enviar_tudo(self.raiz, False, 0))
                self._json({"ok": True, "job_id": job.id})
            elif action == "enviar_tudo":
                job = svc.JOBS.iniciar("Envio real", svc.etapas_enviar_tudo(self.raiz, True, 0))
                self._json({"ok": True, "job_id": job.id})
            elif action == "simular_limpeza":
                job = svc.JOBS.iniciar("Simulação de limpeza", svc.etapas_liberar_espaco(self.raiz, False))
                self._json({"ok": True, "job_id": job.id})
            elif action == "executar_limpeza":
                job = svc.JOBS.iniciar("Liberação de espaço", svc.etapas_liberar_espaco(self.raiz, True))
                self._json({"ok": True, "job_id": job.id})
            elif action == "abrir_revisao":
                host = self.headers.get("Host", "")
                voltar_url = f"http://{host}/#revisar" if host else ""
                job = svc.abrir_revisao(self.raiz, voltar_url=voltar_url)
                self._json({"ok": True, "job_id": job.id})
            else:
                self._json({"erro": "ação desconhecida"}, 400)
        except Exception as exc:
            self._json({"erro": str(exc)}, 500)

    def _consultar_acervo(self):
        temporario = None
        try:
            if svc.JOBS.ultimo() and svc.JOBS.ultimo().estado == 'rodando':
                raise RuntimeError('Aguarde a tarefa atual terminar antes de consultar.')
            temporario = tempfile.TemporaryDirectory(prefix='biblio-consulta-')
            base = pathlib.Path(temporario.name)
            form = cgi.FieldStorage(fp=self.rfile, headers=self.headers,
                                    environ={'REQUEST_METHOD':'POST'})
            campos = form['files'] if 'files' in form else []
            if not isinstance(campos, list): campos = [campos]
            for item in campos:
                rel = pathlib.PurePosixPath(getattr(item, 'filename', '') or '')
                if rel.is_absolute() or '..' in rel.parts or rel.suffix.lower() not in {'.pdf','.opf'}:
                    continue
                destino = base / str(rel)
                if destino.exists():
                    raise RuntimeError('Seleção contém nomes repetidos; consulte uma pasta por vez.')
                destino.parent.mkdir(parents=True, exist_ok=True)
                with destino.open('wb') as f: shutil.copyfileobj(item.file, f)
            if not any(base.rglob('*.pdf')) and not any(p.suffix.lower() == '.opf' for p in base.rglob('*')):
                if not any(p.suffix.lower() == '.pdf' for p in base.rglob('*')):
                    raise RuntimeError('Nenhum PDF ou OPF selecionado.')
            job = svc.JOBS.iniciar('Consulta no Biblio — sem preparo', [svc.Etapa(
                'Identificação leve e consulta à API', svc.python_cmd('consultar-acervo.py',
                    '--entrada', str(base), '--saida', str(self.raiz / '_controle' / 'consultas-acervo')))])
            # Só a cópia temporária do seletor é removida ao terminar; nunca a origem.
            def limpar(tmp, tarefa):
                import time
                while tarefa.estado == 'rodando': time.sleep(0.5)
                tmp.cleanup()
            threading.Thread(target=limpar, args=(temporario,job), daemon=True).start()
            temporario = None
            self._json({'ok':True,'job_id':job.id})
        except Exception as exc:
            if temporario: temporario.cleanup()
            self._json({'erro':str(exc)},400)

    def _upload(self):
        try:
            svc.inicializar_biblioteca(self.raiz)
            entrada = self.raiz / "00-ENTRADA"
            form = cgi.FieldStorage(fp=self.rfile, headers=self.headers,
                                    environ={"REQUEST_METHOD": "POST"})
            campos = form["files"] if "files" in form else []
            if not isinstance(campos, list):
                campos = [campos]
            copiados = 0
            for item in campos:
                if not getattr(item, "filename", ""):
                    continue
                nome = pathlib.Path(item.filename).name
                destino = entrada / nome
                if destino.exists():
                    destino = entrada / f"{destino.stem}-{copiados + 1}{destino.suffix}"
                with destino.open("wb") as f:
                    shutil.copyfileobj(item.file, f)
                copiados += 1
            self._json({"ok": True, "message": f"{copiados} arquivo(s) importado(s)."})
        except Exception as exc:
            self._json({"erro": str(exc)}, 500)


def porta_ocupada_por_biblio(porta: int) -> bool:
    for caminho in ("/api/health", "/api/status"):
        try:
            with urllib.request.urlopen(
                    f"http://127.0.0.1:{porta}{caminho}",
                    timeout=(0.8 if caminho == "/api/health" else 4.0)) as resp:
                dados = json.loads(resp.read().decode("utf-8"))
        except Exception:
            continue
        if dados.get("app") == APP_ID:
            return True
        # Compatibilidade com uma instância antiga do mesmo Preparador,
        # anterior ao endpoint /api/health.
        if caminho == "/api/status" and "contagens" in dados and "raiz" in dados:
            return True
    return False


def porta_disponivel(porta: int) -> bool:
    with socket.socket() as s:
        try:
            s.bind(("127.0.0.1", porta))
            return True
        except OSError:
            return False


def resolver_porta(inicial: int, abrir: bool) -> tuple[int, bool]:
    """Retorna (porta, reutilizada). Porta 0 continua útil para testes."""
    if inicial == 0:
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            return int(s.getsockname()[1]), False
    if porta_ocupada_por_biblio(inicial):
        url = f"http://127.0.0.1:{inicial}/"
        print(f"Biblio Preparador já está aberto em: {url}", flush=True)
        if abrir:
            webbrowser.open(url)
        return inicial, True
    if porta_disponivel(inicial):
        return inicial, False
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        alternativa = int(s.getsockname()[1])
    print(
        f"Porta fixa {inicial} ocupada; usando porta livre {alternativa}.",
        flush=True)
    return alternativa, False


def main():
    ap = argparse.ArgumentParser(description="Interface visual local do Biblio Preparador")
    ap.add_argument("--raiz", default=str(svc.biblioteca_padrao()))
    ap.add_argument("--porta", type=int, default=PORTA_PADRAO)
    ap.add_argument("--abrir", action="store_true")
    args = ap.parse_args()
    Handler.raiz = pathlib.Path(args.raiz).expanduser().resolve()
    svc.inicializar_biblioteca(Handler.raiz)
    porta, reutilizada = resolver_porta(args.porta, args.abrir)
    if reutilizada:
        return 0
    servidor = ThreadingHTTPServer(("127.0.0.1", porta), Handler)
    url = f"http://127.0.0.1:{porta}/"
    print(f"Biblio Preparador visual aberto em: {url}", flush=True)
    if args.abrir:
        webbrowser.open(url)
    try:
        servidor.serve_forever()
    except KeyboardInterrupt:
        print("\nBiblio Preparador encerrado.")
    finally:
        servidor.server_close()


if __name__ == "__main__":
    main()
