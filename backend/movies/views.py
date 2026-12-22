from django_countries import countries
from drf_spectacular.utils import extend_schema
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import AllowAny
from rest_framework.response import Response

from . import serializers as s
from .providers import get_provider
from .providers.base import Query


def params(request, schema):
    serializer = schema(data=request.query_params)
    serializer.is_valid(raise_exception=True)
    data = serializer.validated_data
    if issubclass(schema, s.RegionParams) and "region" not in data:
        data["region"] = str(getattr(request.user, "region", "IN"))
    return data


@extend_schema(operation_id="movies_list", parameters=[s.SearchParams], responses=s.Results)
@api_view(["GET"])
@permission_classes([AllowAny])
def movies(request):
    """Search, discover or browse a regional release window."""
    query = Query(**params(request, s.SearchParams))
    return Response(s.Results(get_provider().movies(query)).data)


@extend_schema(parameters=[s.RegionParams], responses=s.Detail)
@api_view(["GET"])
@permission_classes([AllowAny])
def detail(request, movie_id: int):
    """Get credits, a YouTube trailer key and the confirmed local release date."""
    region = params(request, s.RegionParams)["region"]
    return Response(s.Detail(get_provider().detail(movie_id, region)).data)


@extend_schema(parameters=[s.PageParams], responses=s.Results)
@api_view(["GET"])
@permission_classes([AllowAny])
def similar(request, movie_id: int):
    query = Query(**params(request, s.PageParams))
    return Response(s.Results(get_provider().similar(movie_id, query)).data)


@extend_schema(parameters=[s.PeopleParams], responses=s.PeopleResults)
@api_view(["GET"])
@permission_classes([AllowAny])
def people(request):
    data = params(request, s.PeopleParams)
    return Response(s.PeopleResults(get_provider().people(data["q"], data["page"])).data)


@extend_schema(responses=s.Option(many=True))
@api_view(["GET"])
@permission_classes([AllowAny])
def genres(request):
    return Response(get_provider().genres())


@extend_schema(responses=s.Option(many=True))
@api_view(["GET"])
@permission_classes([AllowAny])
def languages(request):
    return Response(get_provider().languages())


@extend_schema(responses=s.Regions)
@api_view(["GET"])
@permission_classes([AllowAny])
def regions(request):
    return Response({
        "demo": get_provider().name == "demo",
        "regions": [{"id": code, "name": str(name)} for code, name in countries],
    })
