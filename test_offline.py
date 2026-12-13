"""İnternetsiz deneme: sahte API verisiyle modeli ve analizi çalıştırır.  python test_offline.py"""
import json

import analyzer


class SahteAPI:
    kalan_istek = "test"

    def mac(self, fid):
        return {
            "fixture": {"id": fid, "status": {"short": "2H", "elapsed": 63}},
            "league": {"id": 203, "season": 2026, "name": "Süper Lig", "country": "Turkey"},
            "teams": {"home": {"id": 1, "name": "Ev FK"}, "away": {"id": 2, "name": "Deplasman SK"}},
            "goals": {"home": 0, "away": 1},
            "events": [{"type": "Card", "detail": "Red Card", "team": {"id": 2}}],
            "statistics": [
                {"team": {"id": 1}, "statistics": [{"type": "Shots on Goal", "value": 6},
                                                    {"type": "Total Shots", "value": 15},
                                                    {"type": "expected_goals", "value": "1.62"}]},
                {"team": {"id": 2}, "statistics": [{"type": "Shots on Goal", "value": 2},
                                                    {"type": "Total Shots", "value": 5},
                                                    {"type": "expected_goals", "value": "0.48"}]},
            ],
        }

    def takim_istatistik(self, lig, sezon, tid):
        g = {1: (1.9, 0.9, 1.4, 1.2), 2: (1.3, 1.1, 1.0, 1.5)}[tid]
        return {"fixtures": {"played": {"total": 13}},
                "goals": {"for": {"average": {"home": str(g[0]), "away": str(g[2])}},
                          "against": {"average": {"home": str(g[1]), "away": str(g[3])}}}}

    def canli_oranlar(self, fid):
        return [{"odds": [
            {"name": "Fulltime Result", "values": [{"value": "Home", "odd": "3.40"},
                                                   {"value": "Draw", "odd": "3.10"},
                                                   {"value": "Away", "odd": "2.30"}]},
            {"name": "Over/Under Line", "values": [{"value": "Over", "odd": "1.95", "handicap": "1.5"},
                                                   {"value": "Under", "odd": "1.85", "handicap": "1.5"}]},
            {"name": "Both Teams To Score", "values": [{"value": "Yes", "odd": "1.90"},
                                                       {"value": "No", "odd": "1.85"}]},
        ]}]


if __name__ == "__main__":
    print(json.dumps(analyzer.mac_analizi(SahteAPI(), 999), ensure_ascii=False, indent=2))
