"""Generate v2106 tracking templates inside the project build tree only."""
from pathlib import Path


def tracking_templates(cloud_header, cloud_source, kinematic):
    def once(text, before, after):
        if text.count(before) != 1:
            raise ValueError('Unsupported v2106 tracking source: ' + before[:40])
        return text.replace(before, after)

    # Existing callers keep the original move signature and reset behaviour.
    start = cloud_header.index('            template<class TrackCloudType>\n            void move\n')
    end = cloud_header.index(');', start) + 2
    declaration = cloud_header[start:end]
    cloud_header = once(cloud_header, declaration, declaration + '\n\n'
        '            //- Track once with previously initialized step fractions\n'
        + declaration.replace('void move', 'void movePrepared'))
    start = cloud_source.index('template<class ParticleType>\ntemplate<class TrackCloudType>\nvoid Foam::Cloud<ParticleType>::move\n')
    end = cloud_source.index('\n{', start) + 2
    signature = cloud_source[start:end]
    reset = """    // Initialise the stepFraction moved for the particles
    forAllIters(*this, pIter)
    {
        pIter().reset();
    }
"""
    cloud_source = once(cloud_source, reset, '')
    cloud_source = once(cloud_source, signature, signature + '\n' + reset
        + '    movePrepared(cloud, td, trackTime);\n}\n\n\n'
        + signature.replace('::move\n', '::movePrepared\n'))
    kinematic = once(kinematic, '        injectors_.inject(cloud, td);', """
        // Reset resident parcels before new ones receive their birth fraction.
        forAllIters(cloud, iter)
        {
            iter().reset();
        }
        injectors_.inject(cloud, td);""".lstrip('\n'))
    kinematic = once(kinematic, '\n    CloudType::move(cloud, td, solution_.trackTime());',
        '\n    CloudType::movePrepared(cloud, td, solution_.trackTime());')
    return {'Cloud.H': cloud_header, 'Cloud.C': cloud_source, 'KinematicCloud.C': kinematic}
