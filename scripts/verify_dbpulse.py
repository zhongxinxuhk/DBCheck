#!/usr/bin/env python3
# Copyright 2025-2026 sec.hn.cn (X.U zx) <xuzhongxin@sec.hn.cn>
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0

"""Dependency-free checks for fork branding, update links and release paths."""

# ── 衍生创作署名 / Derivative Work Attribution（追加，不替代上方 fiyo 原始署名）──

import ast
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from modules.core.brand import PRODUCT_NAME_EN, PRODUCT_NAME_ZH, SYSTEM_UPDATE_URL
from i18n import _LANGS, get_all_translations, t


def main():
    assert PRODUCT_NAME_EN == 'DBPulse'
    assert PRODUCT_NAME_ZH == '数据库智能巡检系统'
    # 更新/公告源改为预置的官网地址，避免 GitHub 直连不可用。
    assert SYSTEM_UPDATE_URL == 'https://dbcheck.top/announcement.json'
    assert '/releases' not in SYSTEM_UPDATE_URL
    for lang in _LANGS:
        data = get_all_translations(lang)
        assert data['login.title'] == 'DBPulse', lang
        assert 'RaccoonX' in data['login.copyright'], lang
        assert 'fiyo' in data['login.copyright'], lang
        assert t('login.title', lang) == data['login.title']
        assert data['webui.about_grayscale_note'] == _LANGS[lang]['webui.about_grayscale_note'], lang
        assert data['webui.license_key_placeholder'] == _LANGS[lang]['webui.license_key_placeholder'], lang
    assert 'DBCheck/drivers/' in t('webui.yashandb_driver_desc', 'en')
    template = (ROOT / 'web_templates/index.html').read_text(encoding='utf-8-sig')
    # 系统信息页只展示版本及运行信息。
    for removed in ('sysInfoUpdCardX1', 'sysInfoLogoCardX1', 'sysInfoOssCardX1', 'system-update-link', 'sysinfo-announce-list'):
        assert removed not in template, removed
    # Host 行已在系统信息页重构时移除，仅保留当前页面存在的语言字段作为校验锚点。
    assert 'id="sysinfo-lang"' in template
    assert 'GitHub Releases →' not in template
    visible_template = template.split('-->', 1)[-1]
    assert 'about-credit-row' not in visible_template or 'aboutCreditUpstreamX1' not in visible_template
    assert '基于 RaccoonX / DBCheck · ©' not in visible_template
    # Verify all packaging producers and consumers agree on the renamed paths.
    for platform in ('windows', 'linux', 'macos'):
        text = (ROOT / 'build' / f'dbcheck_{platform}.spec').read_text()
        ast.parse(text)
        assert "name='DBPulse-" in text
    portable_workflow = (ROOT / '.github/workflows/portable-release.yml').read_text()
    assert 'release-assets/DBPulse-Windows-x86_64.zip' in portable_workflow
    assert 'portable-component-linux' not in portable_workflow
    release_workflow=(ROOT/'.github/workflows/build-release.yml').read_text()
    assert './.github/workflows/portable-release.yml' in release_workflow
    assert 'needs: [checks, version, packages]' in release_workflow
    for name in ('docker.yml', 'docker-multiarch.yml'):
        text = (ROOT / '.github/workflows' / name).read_text()
        assert 'ghcr.io/zhongxinxuhk/dbpulse' in text
        assert 'ghcr.io/fiyo/dbcheck' not in text
        assert 'jackge12345/dbcheck' not in text
    package_script = (ROOT / 'build/package_windows.py').read_text()
    assert '"%~dp0"' in package_script and '"%%~dp0"' not in package_script
    print(f'OK: DBPulse branding in {len(_LANGS)} languages, update URL, attribution and release paths')


if __name__ == '__main__':
    main()
