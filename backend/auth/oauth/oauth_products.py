"""Produtos OAuth oferecidos pelo broker e seus destinos locais."""

from __future__ import annotations

from backend.host.types.api import Integration

# Cada produto tem seu próprio consentimento e armazenamento de tokens.
_PRODUCTS = (
    ("google-calendar", "Google Calendar", "https://developers.google.com/calendar"),
    ("google-docs", "Google Docs", "https://developers.google.com/docs"),
    ("google-sheets", "Google Sheets", "https://developers.google.com/sheets"),
    ("google-slides", "Google Slides", "https://developers.google.com/slides"),
    ("google-forms", "Google Forms", "https://developers.google.com/forms"),
    ("google-photos", "Google Photos", "https://developers.google.com/photos"),
    ("google-tasks", "Google Tasks", "https://developers.google.com/tasks"),
    ("google-contacts", "Google Contacts", "https://developers.google.com/people"),
    ("google-classroom", "Google Classroom", "https://developers.google.com/classroom"),
    ("google-analytics", "Google Analytics", "https://developers.google.com/analytics"),
    (
        "google-search-console",
        "Google Search Console",
        "https://developers.google.com/webmaster-tools",
    ),
    ("google-ads", "Google Ads", "https://developers.google.com/google-ads"),
    ("youtube", "YouTube", "https://developers.google.com/youtube"),
    (
        "outlook-mail",
        "Outlook Mail",
        "https://learn.microsoft.com/graph/api/resources/mail-api-overview",
    ),
    (
        "outlook-calendar",
        "Outlook Calendar",
        "https://learn.microsoft.com/graph/api/resources/calendar",
    ),
    (
        "onedrive",
        "OneDrive",
        "https://learn.microsoft.com/graph/api/resources/onedrive",
    ),
    (
        "sharepoint",
        "SharePoint",
        "https://learn.microsoft.com/graph/api/resources/sharepoint",
    ),
    (
        "excel",
        "Microsoft Excel",
        "https://learn.microsoft.com/graph/api/resources/excel",
    ),
    (
        "microsoft-todo",
        "Microsoft To Do",
        "https://learn.microsoft.com/graph/api/resources/todo-overview",
    ),
    (
        "microsoft-teams",
        "Microsoft Teams",
        "https://learn.microsoft.com/graph/teams-concept-overview",
    ),
    ("microsoft", "Microsoft", "https://learn.microsoft.com/graph"),
    ("jira", "Jira", "https://developer.atlassian.com/cloud/jira/"),
    ("confluence", "Confluence", "https://developer.atlassian.com/cloud/confluence/"),
    ("bitbucket", "Bitbucket", "https://developer.atlassian.com/cloud/bitbucket/"),
    ("mailchimp", "Mailchimp", "https://mailchimp.com/developer/"),
    ("hubspot", "HubSpot", "https://developers.hubspot.com/"),
    ("zoom", "Zoom", "https://developers.zoom.us/"),
    ("reddit", "Reddit", "https://www.reddit.com/prefs/apps"),
    ("pinterest", "Pinterest", "https://developers.pinterest.com/"),
    ("x", "X", "https://developer.x.com/"),
    ("twitch", "Twitch", "https://dev.twitch.tv/"),
    ("tiktok", "TikTok", "https://developers.tiktok.com/"),
    (
        "instagram",
        "Instagram",
        "https://developers.facebook.com/docs/instagram-platform/",
    ),
    ("threads", "Threads", "https://developers.facebook.com/docs/threads/"),
    ("facebook-pages", "Facebook Pages", "https://developers.facebook.com/docs/pages/"),
    ("linear", "Linear", "https://developers.linear.app/"),
    ("notion", "Notion", "https://developers.notion.com/"),
    ("discord", "Discord", "https://discord.com/developers/docs/intro"),
    ("asana", "Asana", "https://developers.asana.com/"),
    ("spotify", "Spotify", "https://developer.spotify.com/"),
    ("linkedin", "LinkedIn", "https://learn.microsoft.com/linkedin/"),
    ("dropbox", "Dropbox", "https://www.dropbox.com/developers"),
    ("figma", "Figma", "https://developers.figma.com/"),
    ("clickup", "ClickUp", "https://developer.clickup.com/"),
    ("pipedrive", "Pipedrive", "https://developers.pipedrive.com/"),
    ("airtable", "Airtable", "https://airtable.com/developers"),
    ("todoist", "Todoist", "https://developer.todoist.com/"),
    ("monday", "Monday.com", "https://developer.monday.com/"),
    ("canva", "Canva", "https://www.canva.dev/"),
)


def oauth_products() -> list[Integration]:
    """Descreve os produtos adicionais disponíveis no broker."""
    return [
        {
            "id": product,
            "name": name,
            "env_var": product.upper().replace("-", "_") + "_ACCESS_TOKEN",
            "kind": "oauth",
            "description": f"Conecte sua conta {name} por OAuth.",
            "docs_url": url,
            "icon": product,
        }
        for product, name, url in _PRODUCTS
    ]
