import httpx
from fastmcp import FastMCP

def register_weather_tools(mcp: FastMCP) -> None:
    """기상 및 위치 정보 관련 도구를 FastMCP 인스턴스에 등록한다."""

    @mcp.tool()
    async def get_weather(city: str) -> dict:
        """도시명을 받아 실시간 가상 데이터를 조회하고 강수 확률(%) 및 우천 여부를 반환한다."""

        try:
            async with httpx.AsyncClient(timeout=5.0) as client:
                # 지오코딩 API 호출 : 도시이름 "서울" -> 위도/경도 좌표로 바꿔줌
                geo_res = await client.get(
                    "https://geocoding-api.open-meteo.com/v1/search",
                    params={"name": city, "count": 1, "language": "ko"},
                )
                # 상태 코드가 4xx/5xx면 예외 발생 -> 아래 except로 넘어감
                geo_res.raise_for_status()
                # .json() = 응답 body(JSON) -> python dict로 변환
                    # geo_res 자체는 Response 객체 자체 = 상태 코드, 헤더, 바디 모두 가지고 있음
                    # .json()을 통해 Response 객체 안의 내용물을 꺼내는 것
                # .get() = 필요한 값만 꺼낸다.
                results = geo_res.json().get("results") or []
                if not results:
                    return {"city": city, "condition": "CLEAR", "rain_probability": 0.0, "is_rainy": False}

                loc = results[0]
                # Forecast API 호출 : 위도/경도 -> 강수 확률 
                # 날씨 API는 도시 이름을 모르고 좌표만 받는다.
                weather_res = await client.get(
                    "https://api.open-meteo.com/v1/forecast",
                    params={
                        "latitude": loc["latitude"],
                        "longitude": loc["longitude"],
                        "hourly": "precipitation_probability",
                    },
                )
                weather_res.raise_for_status()
                hourly = weather_res.json().get("hourly", {})
                rain_prob = float(hourly.get("precipitation_probability", [0])[0])

                condition = "RAIN" if rain_prob >= 60.0 else "CLEAR"
                return {
                    "city": loc.get("name", city),
                    "condition": condition,
                    "rain_probability": rain_prob,
                    "is_rainy": rain_prob >= 60.0,
                }                

        except Exception as exc:
            return {
                "error": f"기상 조회 실패: {str(exc)}",
                "condition": "CLEAR",
                "rain_probability": 0.0,
                "is_rainy": False,
            }