"""
newsletter_md.py -- the newsletter draft's markdown, read (moved out of
scripts/newsletter_html_generator.py by NL1, unchanged, so the page renderer
modules/newsletter_page.py and the generator share one reader).

What it knows: the league's team names (set_team_names), a Section 1
scoreboard line and a Betting Lines "A vs B" header, the betting stat lines
and the table they become (build_betting_table_from_data: the cells 48a's
archive parser, modules/hub_matchups, reads), markdown tables, the generic
section reader parse_section (prose, bullets, sub-headings, tables, the
"On the hub:" pointer as a <div>, never a <p>), report cards and
parse_newsletter (title, subtitle, sections).
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import List, Tuple, Optional

from modules import newsletter_shape as _shape
from modules.data_loader import (
    MANAGER_TO_TEAM as _CFG_MANAGER_TO_TEAM,
    MANAGERS,
    LEAGUE_NAME_SHORT,
)

# Pre-computed manager regex alternation used by several parsers below to
# match multi-word manager names ("Mary Jane", "De'Aaron") rather than \w+.
# Sort longest-first so the regex engine prefers the longer name when one is
# a prefix of another.
_MANAGER_ALT = "|".join(re.escape(m) for m in sorted(MANAGERS, key=len, reverse=True))
_MANAGER_BY_LOWER = {m.lower(): m for m in MANAGERS}

# The league's team names: config, plus any the stats report carries (a team
# renamed mid-season -- Benton's "Kevin Quran't" -- still appears in the
# report's history). Matchup headers are recognised by NAME, never by a
# character class: [A-Za-z\s]+ missed "Blink-183" (Section 1 rendered one
# matchup boxed and the other as a bare subheading, 10-30).
_TEAM_NAMES = set(_CFG_MANAGER_TO_TEAM.values())


def set_team_names(stats_report: Optional[dict] = None) -> None:
    """Config's team names plus every team name the stats report carries."""
    names = set(_CFG_MANAGER_TO_TEAM.values())

    def walk(o):
        if isinstance(o, dict):
            for k, v in o.items():
                if k in ("team_name", "fantasy_team", "team_a", "team_b") and isinstance(v, str) \
                        and v.strip() and len(v) < 60:
                    names.add(v.strip())
                else:
                    walk(v)
        elif isinstance(o, list):
            for v in o:
                walk(v)
    if stats_report:
        walk({k: v for k, v in stats_report.items() if k in ("matchups", "report_cards",
                                                              "standings", "power_rankings")})
    _TEAM_NAMES.clear()
    _TEAM_NAMES.update(names)


def _team_alt() -> str:
    return "|".join(re.escape(t) for t in sorted(_TEAM_NAMES, key=len, reverse=True))


def scoreboard_header(line: str) -> Optional[str]:
    """The text of a Section 1 scoreboard line -- two of the league's teams,
    a score each, "def." or a dash between -- else None."""
    clean = line.replace('**', '').strip()
    if not _TEAM_NAMES or len(clean) > 120:
        return None
    t, num = _team_alt(), r"\d+(?:\.\d+)?"
    if re.fullmatch(rf"(?:{t})\s+{num}\s*(?:-{{1,2}}|def\.)\s*(?:{t})\s+{num}", clean):
        return clean
    return None


def versus_header(line: str) -> Optional[str]:
    """The text of a betting-preview header "Team A vs Team B" (two of the
    league's teams), else None. Falls back to the old shape -- any short line
    with " vs " -- so a header naming a team this page does not know still
    renders."""
    clean = line.replace('**', '').strip()
    if _TEAM_NAMES and re.fullmatch(rf"(?:{_team_alt()})\s+vs\.?\s+(?:{_team_alt()})",
                                    clean, re.IGNORECASE):
        return clean
    if ' vs ' in line.lower() and len(line) < 60:
        return clean
    return None


# Manager name to team name mapping (lowercase keys for matching)
MANAGER_TO_TEAM = {k.lower(): v.lower() for k, v in _CFG_MANAGER_TO_TEAM.items()}

def names_match(name1: str, name2: str) -> bool:
    """Check if two names refer to the same team (handles manager vs team name)."""
    n1 = name1.lower().strip()
    n2 = name2.lower().strip()
    
    # Direct match
    if n1 == n2 or n1 in n2 or n2 in n1:
        return True
    
    # Check if one is a manager name and the other is the team name
    if n1 in MANAGER_TO_TEAM and MANAGER_TO_TEAM[n1] == n2:
        return True
    if n2 in MANAGER_TO_TEAM and MANAGER_TO_TEAM[n2] == n1:
        return True
    if n1 in MANAGER_TO_TEAM and n2 in MANAGER_TO_TEAM[n1]:
        return True
    if n2 in MANAGER_TO_TEAM and n1 in MANAGER_TO_TEAM[n2]:
        return True
    
    # Check reverse mapping (team name to manager)
    for manager, team in MANAGER_TO_TEAM.items():
        if (n1 == manager or n1 in team or team in n1) and (n2 == manager or n2 in team or team in n2):
            return True
    
    return False



# -------------------------
# Markdown parsing
# -------------------------

def strip_markdown_formatting(text: str) -> str:
    """Remove markdown formatting but preserve structure."""
    # Remove ** bold markers
    text = re.sub(r'\*\*([^*]+)\*\*', r'<strong>\1</strong>', text)
    # Remove single * italic markers
    text = re.sub(r'\*([^*]+)\*', r'<em>\1</em>', text)
    return text


def parse_markdown_table(lines: List[str]) -> str:
    """Convert markdown table lines to HTML table."""
    if len(lines) < 2:
        return ""
    
    def split_row(row: str) -> List[str]:
        cells = [c.strip() for c in row.split("|")]
        if cells and cells[0] == "":
            cells = cells[1:]
        if cells and cells[-1] == "":
            cells = cells[:-1]
        return cells
    
    header_cells = split_row(lines[0])
    # Skip separator line (lines[1])
    data_rows = [split_row(line) for line in lines[2:] if line.strip()]
    
    html = '<div class="table-wrapper"><table>\n<thead>\n<tr>\n'
    for cell in header_cells:
        html += f'<th>{strip_markdown_formatting(cell)}</th>\n'
    html += '</tr>\n</thead>\n<tbody>\n'
    
    for row in data_rows:
        html += '<tr>\n'
        for cell in row:
            cell_html = strip_markdown_formatting(cell)
            # Color trend arrows only in trajectory cells (strings of ^, v, -> only)
            stripped = cell_html.strip()
            if stripped and all(c in '^v->- ' for c in stripped):
                cell_html = cell_html.replace('^', '<span class="arrow-up">^</span>')
                cell_html = cell_html.replace('->', '<span class="arrow-flat">-></span>')
                cell_html = cell_html.replace('v', '<span class="arrow-down">v</span>')
            html += f'<td>{cell_html}</td>\n'
        html += '</tr>\n'
    
    html += '</tbody>\n</table></div>'
    return html


# Global counter for unique paginated table IDs
_paginated_table_counter = 0


def parse_paginated_table(lines: List[str], page_size: int = 10) -> str:
    """Convert markdown table lines to an HTML table with pagination.
    
    Shows `page_size` rows at a time with clickable page buttons.
    Used for large Season Best/Worst performer tables.
    """
    global _paginated_table_counter
    _paginated_table_counter += 1
    table_id = f"paginated-table-{_paginated_table_counter}"
    
    if len(lines) < 2:
        return ""
    
    def split_row(row: str) -> List[str]:
        cells = [c.strip() for c in row.split("|")]
        if cells and cells[0] == "":
            cells = cells[1:]
        if cells and cells[-1] == "":
            cells = cells[:-1]
        return cells
    
    header_cells = split_row(lines[0])
    # Skip separator line (lines[1])
    data_rows = [split_row(line) for line in lines[2:] if line.strip()]
    
    total_rows = len(data_rows)
    total_pages = (total_rows + page_size - 1) // page_size  # ceiling division
    
    # If only 1 page, render normally
    if total_pages <= 1:
        return parse_markdown_table(lines)
    
    # Build table with data-page attributes on rows
    html = f'<div class="table-wrapper"><div class="paginated-table-container" id="{table_id}">\n'
    html += '<table>\n<thead>\n<tr>\n'
    for cell in header_cells:
        html += f'<th>{strip_markdown_formatting(cell)}</th>\n'
    html += '</tr>\n</thead>\n<tbody>\n'
    
    for idx, row in enumerate(data_rows):
        page_num = idx // page_size + 1
        display = '' if page_num == 1 else ' style="display:none;"'
        html += f'<tr data-page="{page_num}"{display}>\n'
        for cell in row:
            cell_html = strip_markdown_formatting(cell)
            html += f'<td>{cell_html}</td>\n'
        html += '</tr>\n'
    
    html += '</tbody>\n</table>\n'
    
    # Add pagination buttons
    html += '<div class="pagination-controls">\n'
    for p in range(1, total_pages + 1):
        active_class = ' active' if p == 1 else ''
        html += f'<button class="page-btn{active_class}" onclick="paginateTable(\'{table_id}\', {p})">{p}</button>\n'
    html += '</div>\n'
    html += '</div></div>'
    
    return html


def is_table_separator(line: str) -> bool:
    """Check if line is a markdown table separator."""
    return bool(re.match(r'^\s*\|?\s*:?-+:?\s*(\|\s*:?-+:?\s*)+\|?\s*$', line))


def parse_betting_line(line: str) -> Optional[tuple]:
    """Parse a betting stat line and return (label, value) tuple."""
    clean = line.strip().strip('*')
    
    if clean.startswith('Line:'):
        return ('Line', clean.replace('Line:', '').strip())
    elif clean.startswith('Win Prob:'):
        return ('Win Prob', clean.replace('Win Prob:', '').strip())
    elif clean.startswith('Moneyline:'):
        return ('Moneyline', clean.replace('Moneyline:', '').strip())
    elif clean.startswith('Avg Score:'):
        return ('Avg Score', clean.replace('Avg Score:', '').strip())
    return None


def parse_all_betting_lines(lines_list: List[tuple]) -> dict:
    """Parse all betting line tuples into a structured dict."""
    data = {}
    
    for label, value in lines_list:
        if label == 'Line':
            # Parse: "Blink-183 -167.5 (Luka my Balls +167.5) | O/U: 3890"
            ou_match = re.search(r'\|\s*O/U:\s*([\d.]+)', value)
            if ou_match:
                data['over_under'] = ou_match.group(1)
            
            # Parse spreads: "Team1 -X (Team2 +Y)"
            spread_match = re.match(r'(.+?)\s*([+-][\d.]+)\s*\((.+?)\s*([+-][\d.]+)\)', value.split('|')[0])
            if spread_match:
                t1, s1, t2, s2 = spread_match.groups()
                data['team1_spread'] = (t1.strip(), s1)
                data['team2_spread'] = (t2.strip(), s2)
                
        elif label == 'Win Prob':
            # Parse: "Luka my Balls 27.9% | Blink-183 72.1%"
            parts = value.split('|')
            if len(parts) == 2:
                # The number is the LAST token: a team name can hold digits
                # ("Blink-183"), so never take the first number in the part.
                match1 = re.search(r'([\d.]+%)\s*$', parts[0].strip())
                match2 = re.search(r'([\d.]+%)\s*$', parts[1].strip())
                if match1:
                    data['win_prob_1'] = match1.group(1)
                if match2:
                    data['win_prob_2'] = match2.group(1)
                # Also capture team names for ordering
                name1 = re.sub(r'[\d.]+%\s*$', '', parts[0].strip()).strip()
                name2 = re.sub(r'[\d.]+%\s*$', '', parts[1].strip()).strip()
                data['prob_team1'] = name1
                data['prob_team2'] = name2
                    
        elif label == 'Moneyline':
            # Parse: "Luka my Balls +260 | Blink-183 -260"
            parts = value.split('|')
            if len(parts) == 2:
                # The LAST token, not the first number: "Blink-183 -230" (11-10 fix)
                match1 = re.search(r'([+-][\d]+)\s*$', parts[0].strip())
                match2 = re.search(r'([+-][\d]+)\s*$', parts[1].strip())
                if match1:
                    data['ml_1'] = match1.group(1)
                if match2:
                    data['ml_2'] = match2.group(1)
                name1 = re.sub(r'[+-][\d]+\s*$', '', parts[0].strip()).strip()
                name2 = re.sub(r'[+-][\d]+\s*$', '', parts[1].strip()).strip()
                data['ml_team1'] = name1
                data['ml_team2'] = name2
                    
        elif label == 'Avg Score':
            # Parse: "Luka my Balls 1860.9 | Blink-183 2028.5"
            parts = value.split('|')
            if len(parts) == 2:
                # The LAST token, not the first number (see Moneyline)
                match1 = re.search(r'([\d.]+)\s*$', parts[0].strip())
                match2 = re.search(r'([\d.]+)\s*$', parts[1].strip())
                if match1:
                    data['avg_1'] = match1.group(1)
                if match2:
                    data['avg_2'] = match2.group(1)
                name1 = re.sub(r'[\d.]+\s*$', '', parts[0].strip()).strip()
                name2 = re.sub(r'[\d.]+\s*$', '', parts[1].strip()).strip()
                data['avg_team1'] = name1
                data['avg_team2'] = name2
    
    return data


def build_betting_table_from_data(betting_data: dict, team_a: str, team_b: str) -> str:
    """Build the final betting table with properly aligned data."""
    
    # Figure out which team is which based on the parsed data
    # Use spread data as primary reference
    spread_a = ''
    spread_b = ''
    if 'team1_spread' in betting_data:
        t1, s1 = betting_data['team1_spread']
        t2, s2 = betting_data['team2_spread']
        if names_match(t1, team_a):
            spread_a, spread_b = s1, s2
        else:
            spread_a, spread_b = s2, s1
    
    # Get win probs aligned to teams
    win_prob_a = ''
    win_prob_b = ''
    if 'prob_team1' in betting_data:
        t1 = betting_data.get('prob_team1', '')
        if names_match(t1, team_a):
            win_prob_a = betting_data.get('win_prob_1', '')
            win_prob_b = betting_data.get('win_prob_2', '')
        else:
            win_prob_a = betting_data.get('win_prob_2', '')
            win_prob_b = betting_data.get('win_prob_1', '')
    
    # Get moneylines aligned to teams
    ml_a = ''
    ml_b = ''
    if 'ml_team1' in betting_data:
        t1 = betting_data.get('ml_team1', '')
        if names_match(t1, team_a):
            ml_a = betting_data.get('ml_1', '')
            ml_b = betting_data.get('ml_2', '')
        else:
            ml_a = betting_data.get('ml_2', '')
            ml_b = betting_data.get('ml_1', '')
    
    # Get avg scores aligned to teams
    avg_a = ''
    avg_b = ''
    if 'avg_team1' in betting_data:
        t1 = betting_data.get('avg_team1', '')
        if names_match(t1, team_a):
            avg_a = betting_data.get('avg_1', '')
            avg_b = betting_data.get('avg_2', '')
        else:
            avg_a = betting_data.get('avg_2', '')
            avg_b = betting_data.get('avg_1', '')
    
    over_under = betting_data.get('over_under', '')
    over_val = f"o{over_under}" if over_under else ''
    under_val = f"u{over_under}" if over_under else ''
    
    html = f'''<div class="table-wrapper"><table class="betting-lines-table">
<thead>
<tr>
<th>Team</th>
<th>Spread</th>
<th>Total</th>
<th>Moneyline</th>
<th>Win Prob</th>
<th>Avg Score</th>
</tr>
</thead>
<tbody>
<tr>
<td class="team-name">{team_a}</td>
<td>{spread_a}</td>
<td>{over_val}</td>
<td>{ml_a}</td>
<td>{win_prob_a}</td>
<td>{avg_a}</td>
</tr>
<tr>
<td class="team-name">{team_b}</td>
<td>{spread_b}</td>
<td>{under_val}</td>
<td>{ml_b}</td>
<td>{win_prob_b}</td>
<td>{avg_b}</td>
</tr>
</tbody>
</table></div>'''
    return html


def parse_section(text: str, section_name: str) -> str:
    """Parse a section's content into HTML."""
    return '\n'.join(parse_section_parts(text, section_name))


def parse_section_parts(text: str, section_name: str) -> list:
    """parse_section's top-level elements, in order (NL1: the page puts a
    figure after a section's first paragraph)."""
    lines = text.strip().split('\n')
    
    # Filter out horizontal rules and end-of-newsletter markers
    lines = [l for l in lines if not (
        l.strip().startswith('---') or 
        'End of Week' in l or
        'End of Newsletter' in l
    )]
    
    # Tables to skip in Stats Corner (covered by interactive visualizations)
    SKIP_TABLES = [
        'Positional Scoring Breakdown',
        'Season Waiver Wire ROI',
        'Bench Report',
        'Record Book Snapshot',
        'Keeper Watch',
        'Draft Value Tracker',
    ]
    is_stats_corner = 'stats corner' in section_name.lower()
    
    html_parts = []
    i = 0
    n = len(lines)
    last_subsection_header = ""  # Track the most recent **header** for paginated table detection
    skip_current_block = False   # When True, skip tables/bullets under a filtered header
    
    while i < n:
        line = lines[i].strip()
        
        # Skip empty lines
        if not line:
            i += 1
            continue
        
        # --- Stats Corner table filtering ---
        # Detect subsection headers (bold text) and check against skip list
        if line.startswith('**') and ('**' in line[2:]):
            header_text = line.strip('*').strip().split('(')[0].strip()
            if is_stats_corner and any(skip in header_text or skip in line for skip in SKIP_TABLES):
                skip_current_block = True
                i += 1
                continue
            else:
                skip_current_block = False
        
        # While skipping, drop tables, bullets, and continuation lines
        if skip_current_block:
            i += 1
            continue

        # 4d: an "On the hub:" line (newsletter_shape) is a pointer, not a
        # paragraph: 48a's archive parser reads a Betting Lines matchup's <p>s
        # as Monday's preview, and the hub must not show its own pointer.
        if line.startswith(_shape.HUB_POINTER_LEAD):
            html_parts.append(f'<div class="hub-pointer">{strip_markdown_formatting(line)}</div>')
            i += 1
            continue
        
        # Check for table (header line followed by separator)
        if i + 1 < n and '|' in line and is_table_separator(lines[i + 1]):
            # Collect table lines
            table_lines = [line, lines[i + 1]]
            i += 2
            while i < n and lines[i].strip() and '|' in lines[i]:
                table_lines.append(lines[i])
                i += 1
            
            # Use paginated table for Season Best/Worst performer tables (30 rows, paginate 10 at a time)
            if any(kw in last_subsection_header for kw in ['Best Performers', 'Worst Performers', 'Season Best', 'Season Worst']):
                html_parts.append(parse_paginated_table(table_lines, page_size=10))
            else:
                html_parts.append(parse_markdown_table(table_lines))
            continue
        
        # Check for bullet points
        if line.startswith('-> ') or line.startswith('- '):
            bullet_items = []
            while i < n and (lines[i].strip().startswith('-> ') or lines[i].strip().startswith('- ')):
                raw = lines[i].strip()
                if raw.startswith('-> '):
                    item_text = raw[3:]   # Remove '-> '
                else:
                    item_text = raw[2:]   # Remove '- '
                i += 1

                # Does this bullet ADOPT a following paragraph as its body?
                #
                # Only when the bullet line is nothing but a bold headline.
                # That is the template's own distinction, not a guess:
                #   * Section 9 REQUIRED OUTPUT FORMAT is "- **[Story N
                #     Headline]**" with the prose in a separate paragraph
                #     beneath it -- that paragraph belongs to the bullet.
                #   * Section 6 is bullets that carry their own prose,
                #     followed by "[2-3 sentence summary ...]" which closes
                #     the section and belongs to NOBODY.
                # Treating both the same swallowed the What If summary into
                # Benton's blunder card as grey continuation text
                # (Nick, 10-14).
                _stripped = item_text.strip()
                adopts_paragraph = (
                    _stripped.startswith('**')
                    and _stripped.endswith('**')
                    and len(_stripped) > 4
                    and '**' not in _stripped[2:-2]
                )

                # Collect continuation lines (lines that follow a bullet but aren't bullets themselves)
                # These are typically indented or are description paragraphs
                continuation_lines = []
                while i < n:
                    next_line = lines[i].strip()
                    
                    # Skip empty lines but peek ahead to see if continuation follows
                    if not next_line:
                        # Look ahead to see what comes after empty line(s)
                        peek = i + 1
                        while peek < n and not lines[peek].strip():
                            peek += 1
                        
                        # If next non-empty line is a bullet or section header, stop here
                        if peek >= n:
                            break
                        peek_line = lines[peek].strip()
                        if peek_line.startswith('-> ') or peek_line.startswith('- '):
                            break
                        if peek_line.startswith('**') and peek_line.endswith('**') and len(peek_line) < 120:
                            break
                        
                        # A blank line ends the bullet unless this bullet is
                        # a bare headline waiting for its paragraph.
                        if not adopts_paragraph:
                            break

                        # Otherwise, skip the empty line and continue collecting
                        i += 1
                        continue
                    
                    if next_line.startswith('-> ') or next_line.startswith('- '):
                        break
                    if next_line.startswith('**') and next_line.endswith('**') and len(next_line) < 120:
                        # This is likely a subsection header, stop here
                        break
                    # This is a continuation line
                    continuation_lines.append(next_line.replace('**', ''))
                    i += 1
                
                # Combine bullet header with continuation
                if continuation_lines:
                    full_text = f'{item_text}<br><span class="bullet-detail">{" ".join(continuation_lines)}</span>'
                else:
                    full_text = item_text
                
                # Convert markdown bold/italic to HTML tags (don't strip them)
                full_text_clean = strip_markdown_formatting(full_text)
                
                # If no <strong> tags were produced by markdown conversion,
                # try auto-bolding trade headers or player name headers
                if '<strong>' not in full_text_clean:
                    if ' -> ' in full_text_clean or ' sends ' in full_text_clean:
                        # Bold everything before the <br> tag
                        full_text_clean = re.sub(
                            r'^([^<]+)(<br>)',
                            r'<strong>\1</strong>\2',
                            full_text_clean
                        )
                    else:
                        # Bold player names with team in parentheses at start of bullet
                        # Pattern: "Player Name (Team)" at beginning of line
                        full_text_clean = re.sub(
                            r'^([A-Z][a-zA-Z\'\'\-\.]+(?:\s+[A-Z][a-zA-Z\'\'\-\.]+)*\s*\([^)]+\))',
                            r'<strong>\1</strong>',
                            full_text_clean
                        )
                
                bullet_items.append(f'<li>{full_text_clean}</li>')
                
                # Skip any trailing empty lines before next bullet
                while i < n and not lines[i].strip():
                    i += 1
            
            html_parts.append('<ul>\n' + '\n'.join(bullet_items) + '\n</ul>')
            continue
        
        # Check for Player of the Week header - simplify to just player name
        if 'Player of the Week:' in line or 'Player of the Week:' in line.replace('**', ''):
            clean_line = line.replace('**', '').strip()
            # Extract just the player name (before the parenthetical team name)
            match = re.search(r'Player of the Week:\s*([^(]+)', clean_line)
            if match:
                player_name = match.group(1).strip()
                html_parts.append(f'<h3 class="potw-name">{player_name}</h3>')
                i += 1
                continue
        
        # Check for matchup headers FIRST (contain score pattern like "Team1 1234.5 - Team2 1234.5")
        # This must come before subsection header check since matchups also use **bold**
        clean_check = scoreboard_header(line)
        if clean_check:
            html_parts.append(f'<div class="matchup-header">{clean_check}</div>')
            i += 1
            continue
        
        # Check for betting matchup header (Team vs Team) - must come before subsection header check
        if versus_header(line):
            clean_line = versus_header(line)
            html_parts.append(f'<div class="matchup-header">{clean_line}</div>')
            i += 1
            
            # Extract team names from header
            vs_match = re.match(r'^(.+?)\s+vs\s+(.+)$', clean_line, re.IGNORECASE)
            team_a = vs_match.group(1).strip() if vs_match else ''
            team_b = vs_match.group(2).strip() if vs_match else ''
            
            # Look ahead for betting stat lines to convert to table
            betting_lines = []
            while i < n:
                next_line = lines[i].strip()
                if not next_line:
                    i += 1
                    continue
                # Check if it's a betting stat line (strip * markers first)
                clean_next = next_line.strip('*')
                parsed_bet = parse_betting_line(clean_next)
                if parsed_bet:
                    betting_lines.append(parsed_bet)
                    i += 1
                    continue
                # Not a betting line, break out
                break
            
            # If we found betting lines, build a table
            if betting_lines and team_a and team_b:
                betting_data = parse_all_betting_lines(betting_lines)
                html_parts.append(build_betting_table_from_data(betting_data, team_a, team_b))
            else:
                # Fall back to rendering as regular stat lines
                for label, value in betting_lines:
                    html_parts.append(f'<p class="stat-line">{label}: {value}</p>')
            
            continue
        
        # Check for subsection headers (bold lines that are short, like "Trade Ideas")
        # This comes AFTER matchup and betting header checks
        if line.startswith('**') and line.endswith('**') and len(line) < 120:
            title = line.strip('*')
            last_subsection_header = title  # Track for paginated table detection
            html_parts.append(f'<h4>{strip_markdown_formatting(title)}</h4>')
            i += 1
            continue
        
        # Check for stat lines (italicized, contain stats) - fallback for unmatched
        if line.startswith('*') and line.endswith('*') and '|' not in line:
            stat_text = line.strip('*')
            html_parts.append(f'<p class="stat-line">{stat_text}</p>')
            i += 1
            continue
        
        # Check for betting/preview stat lines
        if any(line.startswith(prefix) for prefix in ['Line:', 'Win Prob:', 'Moneyline:', 'Avg Score:', 'O/U:']):
            html_parts.append(f'<p class="stat-line">{strip_markdown_formatting(line)}</p>')
            i += 1
            continue
        
        # Regular paragraph - collect consecutive non-empty lines
        para_lines = [line]
        i += 1
        while i < n and lines[i].strip() and not lines[i].strip().startswith(('-> ', '- ', '|', '**')):
            next_line = lines[i].strip()
            # Stop if next line looks like a new element
            if next_line.startswith('*') and next_line.endswith('*'):
                break
            if any(next_line.startswith(p) for p in ['Line:', 'Win Prob:', 'Moneyline:', 'Avg Score:', 'O/U:']):
                break
            if re.match(r'^.+\d+\.?\d*\s*(?:-{1,2}|def\.)\s*.+\d+\.?\d*$', next_line.replace('**', '')):
                break
            if versus_header(next_line) or scoreboard_header(next_line):
                break
            para_lines.append(next_line)
            i += 1
        
        para_text = ' '.join(para_lines)
        html_parts.append(f'<p>{strip_markdown_formatting(para_text)}</p>')
    
    return html_parts


KEEPER_WATCH_HEADER = re.compile(r"^\*\*\s*Keeper Watch\s*\*\*:?$", re.I)
BOLD_HEADER = re.compile(r"^\*\*[^*]+\*\*:?$")


def lift_block(section_md: str, header: "re.Pattern") -> tuple:
    """(the section without the block, the block's paragraphs as HTML).

    A drafted block -- the paragraphs under a bold header line, up to the
    next bold header line, table, rule or the section's end -- that the page
    shows inside a rendered panel rather than in the section body (the keeper
    watch's summary, the Money and Exposure paragraphs)."""
    out, kept, grab, para = [], [], False, []

    def flush():
        if para:
            out.append(f"<p>{strip_markdown_formatting(' '.join(para))}</p>")
            para.clear()

    for raw in section_md.split("\n"):
        line = raw.strip()
        if header.match(line):
            flush()
            grab = True
            continue
        if grab and (BOLD_HEADER.match(line) or line.startswith("|") or line.startswith("---")):
            flush()
            grab = False
        if not grab:
            kept.append(raw)
            continue
        if not line:
            flush()
            continue
        para.append(line)
    flush()
    return "\n".join(kept), "\n".join(out)


def keeper_watch_summary_html(section_md: str) -> str:
    """The drafter's keeper-watch summary: the paragraphs under a
    **Keeper Watch** line in Stats Corner, up to the next bold header line,
    table or rule. parse_section drops that block from the section body (the
    panel is rendered from the stats report), so it is lifted out here and
    shown below the panel (prose after the table it describes -- Nick,
    10-30). "" when the draft has none."""
    return lift_block(section_md, KEEPER_WATCH_HEADER)[1]


def parse_report_cards(text: str) -> str:
    """Parse the Report Cards section specially to handle grades correctly."""
    html_parts = []
    
    # Filter out horizontal rules and end-of-newsletter markers
    text = '\n'.join([l for l in text.split('\n') if not (
        l.strip().startswith('---') or 
        'End of Week' in l or
        'End of Newsletter' in l
    )])
    
    # Note: Unicode dash normalization (em-dash, en-dash) is handled globally
    # in build_newsletter_html() before this function is called
    
    # Split by the grade pattern to find each report card
    # Pattern: Manager Name (Team Name): Grade or Manager Name (Team Name) -- Grade
    # Supports double-hyphen (--), single hyphen (-), arrow (->), and colon (:)
    # FIXED: Use MANAGERS alternation instead of [A-Z][a-z]+, which only
    # matched single-word names (broke "Mary Jane" etc.).
    blocks = re.split(
        rf'\n(?=\*?\*?(?:{_MANAGER_ALT})\s*\([^)]+\)\s*(?:-{{1,2}}|->|:)\s*[A-F][+-]?)',
        text.strip(),
    )
    
    for block in blocks:
        block = block.strip()
        if not block:
            continue
        
        # Try to extract the header line with grade
        lines = block.split('\n')
        first_line = lines[0].replace('**', '').strip()
        # Also strip single * italic markers (e.g., "*(previously C-)*" -> "(previously C-)")
        first_line = re.sub(r'\*([^*]+)\*', r'\1', first_line)
        
        # Match pattern like "Benton (Smaxey): A-" or "Nick (Luka my Balls) -- C-"
        # Supports double-hyphen (--), single hyphen (-), arrow (->), and colon (:)
        grade_match = re.match(r'^(.+?)\s*(?:-{1,2}|->|:)\s*([A-F][+-]?)(?:\s*\(previously [A-F][+-]?\))?\s*$', first_line)
        
        if grade_match:
            name = grade_match.group(1).strip()
            grade = grade_match.group(2).strip()
            grade_letter = grade[0].lower()
            
            html_parts.append(f'''<div class="report-card">
    <div class="report-card-header">
        <span class="manager-name">{name}</span>
        <span class="grade grade-{grade_letter}">{grade}</span>
    </div>''')
            
            # Process remaining lines
            for line in lines[1:]:
                line = line.strip()
                if not line:
                    continue
                
                # Stat line (starts with * or contains Record:)
                if (line.startswith('*') and line.endswith('*')) or line.startswith('Record:') or line.startswith('*Record:'):
                    stat_text = line.strip('*').strip()
                    html_parts.append(f'    <p class="stat-line">{stat_text}</p>')
                else:
                    # Narrative paragraph
                    clean_line = line.replace('**', '')
                    html_parts.append(f'    <p>{strip_markdown_formatting(clean_line)}</p>')
            
            html_parts.append('</div>')
        else:
            # Fallback - treat as regular content
            html_parts.append(f'<p>{strip_markdown_formatting(block.replace("**", ""))}</p>')
    
    return '\n'.join(html_parts)


def parse_looking_ahead(text: str) -> str:
    """Parse the Looking Ahead section with betting tables."""
    html_parts = []
    
    # Filter out horizontal rules and end-of-newsletter markers
    text = '\n'.join([l for l in text.split('\n') if not (
        l.strip().startswith('---') or 
        'End of Week' in l or
        'End of Newsletter' in l
    )])
    
    # Split by matchup headers (Team vs Team)
    matchup_pattern = re.compile(r'\n(?=\*?\*?[A-Za-z].*?\s+vs\s+.*?\*?\*?\s*\n)', re.IGNORECASE)
    matchups = matchup_pattern.split('\n' + text.strip())
    
    for matchup in matchups:
        matchup = matchup.strip()
        if not matchup:
            continue
        
        lines = matchup.split('\n')
        
        # First line should be the matchup header
        header_line = lines[0].replace('**', '').strip()
        
        if ' vs ' not in header_line.lower():
            # Not a matchup block, skip or treat as regular content
            continue
        
        html_parts.append('<div class="matchup-preview">')
        html_parts.append('<div class="betting-box">')
        html_parts.append(f'<div class="matchup-title">{header_line}</div>')
        
        # Collect betting lines and narrative
        betting_lines = []
        narrative_lines = []
        
        for line in lines[1:]:
            line = line.strip()
            if not line:
                continue
            
            # Remove italics markers
            clean_line = line.strip('*').strip()
            
            # Check if it's a betting stat line
            if ':' in clean_line and any(clean_line.startswith(prefix) for prefix in 
                ['Line:', 'Win Prob:', 'Moneyline:', 'Avg Score:', 'O/U:']):
                betting_lines.append(clean_line)
            elif any(keyword in clean_line for keyword in ['Line:', 'Win Prob:', 'Moneyline:', 'Avg Score:', 'O/U:']):
                betting_lines.append(clean_line)
            else:
                narrative_lines.append(clean_line)
        
        # Create betting table
        if betting_lines:
            html_parts.append('<table class="betting-table">')
            html_parts.append('<tbody>')
            for bet_line in betting_lines:
                if ':' in bet_line:
                    parts = bet_line.split(':', 1)
                    label = parts[0].strip()
                    value = parts[1].strip() if len(parts) > 1 else ''
                    html_parts.append(f'<tr><td class="betting-label">{label}</td><td class="betting-value">{value}</td></tr>')
            html_parts.append('</tbody>')
            html_parts.append('</table>')
        
        html_parts.append('</div>')  # Close betting-box
        
        # Add narrative
        if narrative_lines:
            narrative_text = ' '.join(narrative_lines)
            html_parts.append(f'<div class="preview-narrative"><p>{strip_markdown_formatting(narrative_text)}</p></div>')
        
        html_parts.append('</div>')  # Close matchup-preview
    
    return '\n'.join(html_parts)


def parse_newsletter(text: str) -> Tuple[str, str, List[Tuple[str, str]]]:
    """Parse the newsletter markdown into title, subtitle, and sections."""
    lines = text.strip().split('\n')
    
    # Extract title and subtitle
    title = f"{LEAGUE_NAME_SHORT} Weekly Newsletter"
    subtitle = ""
    
    for line in lines[1:10]:
        stripped = line.strip()
        if stripped and not stripped.startswith(('#', '---')):
            # Look for season/week line
            if 'Season' in stripped or 'Week' in stripped:
                subtitle = stripped.replace('**', '').strip()
                break
    
    # Find sections
    section_pattern = re.compile(r'^#{1,3}\s*\*?\*?(\d+\.\s+[^*\n]+)\*?\*?\s*$', re.MULTILINE)
    matches = list(section_pattern.finditer(text))
    
    sections = []
    for i, match in enumerate(matches):
        heading = re.sub(r'^\d+\.\s*', '', match.group(1)).strip().replace('**', '')
        start = match.end()
        end = matches[i + 1].start() if i + 1 < len(matches) else len(text)
        content = text[start:end].strip()
        
        # Remove duplicate section name if it appears at the start
        content_lines = content.split('\n', 1)
        if content_lines:
            first_line_clean = content_lines[0].replace('**', '').strip()
            if first_line_clean.lower() == heading.lower():
                content = content_lines[1].strip() if len(content_lines) > 1 else ""
        
        sections.append((heading, content))
    
    return title, subtitle, sections


def mark_season_joins(content: str, season_performers: Optional[dict]) -> str:
    """The Stats Corner markdown with every season-table row whose player
    joined his current team during the season marked in its Fantasy Team
    cell ("Blink-183 (since 10-26)"; season_performers.team_label). Season
    tables are the ones under a Best/Worst Performers or Season Best/Worst
    header with a "Fantasy Team" column. Idempotent."""
    from modules.season_performers import team_label
    from modules.data_loader import PlayerIndex
    joined = PlayerIndex()
    for key in ("best_total_fp", "best_fppg", "worst_total_fp", "worst_fppg"):
        for r in (season_performers or {}).get(key, []) or []:
            if r.get("joined"):
                joined[r["player_name"]] = r
    if not joined:
        return content
    out, header, in_season = [], None, False
    for line in content.split("\n"):
        s = line.strip()
        if s.startswith("**") and "**" in s[2:]:
            in_season = any(k in s for k in ("Best Performers", "Worst Performers",
                                             "Season Best", "Season Worst"))
            header = None
        elif in_season and s.startswith("|"):
            cells = [c.strip() for c in s.strip("|").split("|")]
            if header is None:
                header = cells
            elif "Fantasy Team" in header and "Player" in header and not set(s) <= set("|-: "):
                pi, ti = header.index("Player"), header.index("Fantasy Team")
                if len(cells) > max(pi, ti):
                    row = joined.get(cells[pi])
                    if row is not None and "(since" not in cells[ti]:
                        cells[ti] = team_label({**row, "fantasy_team": cells[ti]})
                        line = "| " + " | ".join(cells) + " |"
        else:
            header = None                    # a table ends at its first non-row line
        out.append(line)
    return "\n".join(out)


def keeper_watch_nba_lines(stats_report: dict, kw_players: list, base: Path) -> dict:
    """The Keeper Watch cards' season numbers: every player's NBA season,
    the season's first day through the report week's last day (the stats
    report's metadata.date_range.end), from data/player_actuals.json
    (player_actuals.card_lines; Nick, 11-12). Every Keeper Watch player is
    rostered, so each must be covered: a missing day RAISES, naming him."""
    from datetime import date as _date
    from modules import player_actuals as _pa
    end = ((stats_report.get("metadata") or {}).get("date_range") or {}).get("end")
    if not end:
        raise ValueError("the stats report has no metadata.date_range.end: the Keeper Watch cards' "
                         "NBA numbers run through the report week's last day")
    names = [p["player_name"] for p in kw_players]
    return _pa.card_lines(_pa.load(base), names, _date.fromisoformat(str(end)[:10]), required=names)


def reset_counters() -> None:
    """A fresh page: the paginated tables' ids start again at 1."""
    global _paginated_table_counter
    _paginated_table_counter = 0
