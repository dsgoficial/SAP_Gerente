# -*- coding: utf-8 -*-
"""Organização das ferramentas nas abas do painel lateral.

Cada aba é uma lista de (título do grupo, [nomes das ferramentas]) na ordem de exibição. Título
`None` deixa as ferramentas soltas, sem grupo. Os nomes são os mesmos registrados em
`DockDirector`; o que não estiver aqui aparece no fim, no grupo "Outras" (nada some do painel).
"""

GERENCIA = 'gerencia'
CRIACAO = 'criacao'
METADADOS = 'metadados'
CAMPOS = 'campos'
PERIGO = 'perigo'

GRUPO_OUTRAS = 'Outras'

ORGANIZACAO = {
    GERENCIA: [
        ('Acompanhamento e relatórios', [
            'Carregar Camadas de Acompanhamento',
            'Atualizar Camadas de Acompanhamento',
            'Criar Telas de Acompanhamento',
            'Situação do Lote',
            'Resumo de Produção',
            'Status dos Operadores',
            'Relatório de Atividades',
            'Relatório Geral',
            'Relatório de Alterações',
            'Alterações de Fluxo',
            'Problemas Reportados',
        ]),
        ('Controle de atividades', [
            'Abrir Atividade',
            'Abrir Atividade do Operador',
            'Pausar Atividades em Execução',
            'Reiniciar Atividades em Execução ou Pausadas',
            'Avançar Atividades para Próxima Etapa',
            'Retornar Atividades para Etapa Anterior',
            'Preencher Observações',
        ]),
        ('Prioridades', [
            'Definir Atividades Prioritárias',
            'Definir Atividades Prioritárias de Grupo',
            'Gerenciar Fila Prioritária',
            'Gerenciar Fila Prioritária de Grupo',
        ]),
        ('Unidades de trabalho', [
            'Bloquear Unidades de Trabalho',
            'Desbloquear Unidades de Trabalho',
            'Alterar Bloco de Unidade de Trabalho',
            'Redesenhar Unidade de Trabalho',
            'Cortar Unidade de Trabalho',
            'Unir Unidade de Trabalho',
            'Redefinir Propriedades da Unidade de Trabalho',
        ]),
        ('PIT e produtos', [
            'Gerenciar PIT',
            'Exportar Produção Detalhada (PIT)',
            'Exportar Produtos (GeoJSON)',
        ]),
        ('Permissões no banco', [
            'Redefinir Permissões',
            'Revogar Permissões',
            'Revogar Permissões de Usuários',
        ]),
        ('Plugins, atalhos e SAP Local', [
            'Definir Versão Mínima do QGIS',
            'Configurar Atualizador de Plugins',
            'Gerenciador de Plugins',
            'Gerenciador de Atalhos',
            'Configurar SAP Local',
            'Finalizar SAP Local',
        ]),
    ],
    CRIACAO: [
        ('Projeto e lote', [
            'Criar Projeto',
            'Novo Lote (guiado)',
            'Novo Lote (rápido)',
            'Criar Lote',
            'Carregar Produtos',
            'Criar Bloco',
            'Criar Etapas Padrão',
            'Copiar Configurações do Lote',
            'Configurações de Conexão',
        ]),
        ('Unidades de trabalho', [
            'Gerar Unidades de Trabalho',
            'Gerar Unidades de Trabalho Avançado',
            'Carregar Unidades de Trabalho',
            'Copiar Unidades de Trabalho',
            'Deletar Unidades de Trabalho',
        ]),
        ('Atividades', [
            'Criar Todas as Atividades',
            'Criar Atividades',
            'Deletar Atividades Não Iniciadas',
            'Deletar Atividades de Unidade de Trabalho',
        ]),
        ('Insumos', [
            'Gerenciador de Grupos de Insumos',
            'Gerenciador de Insumos',
            'Carregar Metadados de Insumos',
            'Associar Insumos a Unidades de Trabalho',
            'Associar Insumos ao Bloco',
            'Deletar Insumos Associados a Unidades de Trabalho',
            'Insumos por Unidade de Trabalho',
        ]),
        ('Usuários e perfis de produção', [
            'Importar Usuários',
            'Sincronizar Informações de Usuários',
            'Modificar Permissões de Usuários',
            'Gerenciar Perfis de Produção',
            'Associar Usuários a Perfis de Produção',
            'Associar Usuários a Blocos',
        ]),
        ('Estilos, modelos e regras', [
            'Gerenciador de Grupos de Estilos',
            'Gerenciador de Estilos',
            'Configurar Perfis de Estilos',
            'Gerenciador de Modelos',
            'Configurar Perfis de Modelos',
            'Gerenciador de Regras',
            'Configurar Perfis de Regras',
        ]),
        ('Menus, alias, temas e colunas', [
            'Gerenciador de Menus',
            'Configurar Perfis de Menus',
            'Gerenciador de Alias',
            'Configurar Perfis de Alias',
            'Gerenciador de Temas',
            'Configurar Perfis de Temas',
            'Gerenciador de Colunas Ocultas',
            'Configurar Perfis de Colunas Ocultas',
        ]),
        ('Workflows e perfis do operador', [
            'Gerenciador de Workflows',
            'Configurar Perfis de Workflows',
            'Configurar Perfis de Finalização',
            'Configurar Perfis de Dificuldade',
            'Configurar Perfis de Linhagem',
            'Configurar Perfis de Monitoramento',
        ]),
        ('FME', [
            'Configurar Servidores do Gerenciador FME',
            'Configurar Perfis de Rotinas FME',
        ]),
    ],
    METADADOS: [
        (None, [
            'Organizações',
            'Usuários de Metadado',
            'Créditos (QPT)',
            'Informações do Produto',
            'Palavras-chave do Produto',
            'Responsável por Fase',
            'Metadados de Edição da Carta',
            'Sensores da Carta Ortoimagem',
            'Imagens da Carta Ortoimagem',
            'Classes Complementares da Carta Ortoimagem',
            'Gerar JSON de Edição',
            'Gerar Metadados XML',
        ]),
    ],
    CAMPOS: [
        (None, [
            'Gerenciar Campos',
            'Gerenciar Campos e Produtos',
            'Gerenciar Fotos/Vídeos',
            'Gerenciar Tracker',
        ]),
    ],
    PERIGO: [
        (None, [
            'Gerar Projeto de Acompanhamento',
            'Editar Linhas de Produção',
            'Gerenciar Produtos',
            'Importar Camadas',
            'Configurar Camadas',
            'Remover Feições em Área',
            'Limpar Atividades de Usuário',
            'Deletar Unidade de Trabalho sem Atividade',
            'Deletar Produtos sem Unidade de Trabalho',
            'Deletar Lote sem Produto',
            'Limpar Logs do Servidor',
        ]),
    ],
}


def posicao(aba, nome):
    """(título do grupo, índice do grupo, índice da ferramenta no grupo). Ferramentas fora da
    organização vão para o fim, no grupo "Outras" (ou soltas, se a aba não tem grupos)."""
    grupos = ORGANIZACAO.get(aba, [])
    for gi, (titulo, nomes) in enumerate(grupos):
        if nome in nomes:
            return titulo, gi, nomes.index(nome)
    soltas = bool(grupos) and grupos[0][0] is None
    return (None if soltas else GRUPO_OUTRAS), len(grupos), 0
