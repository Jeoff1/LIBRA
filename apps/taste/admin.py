from django.contrib import admin

from .models import TastePick, TastePrediction


class TastePickInline(admin.TabularInline):
    model = TastePick
    extra = 0
    raw_id_fields = ["book"]


@admin.register(TastePrediction)
class TastePredictionAdmin(admin.ModelAdmin):
    list_display = ["created_at", "member", "asked_by", "genres", "relaxed"]
    list_filter = ["created_at"]
    search_fields = ["member__name", "genres"]
    raw_id_fields = ["member"]
    inlines = [TastePickInline]
